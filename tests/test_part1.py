"""Regression checks for medically important decision and integration boundaries."""

import copy
import itertools
import json
import re
import sqlite3
import unittest
from pathlib import Path

from rules_engine import ROOT, load_database, screen_patient, validate_combination
from ucs_reference import find_plan


def patient(**changes):
    base = {"age": 30, "symptoms": ["fever"], "allergies": [], "conditions": [],
            "current_medicines": [], "pregnant": False, "breastfeeding": False,
            "trying_to_conceive": False, "red_flags_reviewed": True,
            "clinician_approved_medicines": []}
    base.update(changes)
    return base


def ids(items):
    return {item["id"] for item in items}


class PartOneTests(unittest.TestCase):
    def test_english_only_package_and_sources(self):
        for path in ROOT.rglob("*"):
            # Skip hidden dirs such as .venv (third-party packages) and .vscode.
            if any(part.startswith(".") for part in path.relative_to(ROOT).parts):
                continue
            if path.suffix in {".py", ".md", ".json", ".csv"}:
                self.assertIsNone(re.search(r"[\u0400-\u04ff]", path.read_text(encoding="utf-8-sig")), str(path))
        kb = load_database()
        self.assertEqual(kb["metadata"]["language"], "en")
        self.assertTrue(all(source["language"] == "en" for source in kb["sources"]))
        with sqlite3.connect(ROOT / "data/medlogic.sqlite") as conn:
            for line in conn.iterdump():
                self.assertIsNone(re.search(r"[\u0400-\u04ff]", line))

    def test_database_integrity_and_sources(self):
        kb = load_database()
        self.assertEqual(len(ids(kb["medicines"])), 20)
        known_sources = {s["id"] for s in kb["sources"]}
        for section in ["medicines", "conditions", "condition_flags", "interactions", "emergency_rules"]:
            for record in kb[section]:
                self.assertTrue(record["source_ids"])
                self.assertLessEqual(set(record["source_ids"]), known_sources)
        self.assertTrue(all(m["demo_cost_units"] >= 0 and m["demo_burden_units"] >= 0 for m in kb["medicines"]))
        with sqlite3.connect(ROOT / "data/medlogic.sqlite") as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(conn.execute("SELECT count(*) FROM medicines").fetchone()[0], 20)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_healthy_adult(self):
        result = screen_patient(patient())
        self.assertIn("paracetamol", ids(result["allowed"]))
        self.assertTrue(result["search_permitted"])

    def test_penicillin_is_a_class_with_multistep_proof(self):
        result = screen_patient(patient(allergies=["penicillin"]))
        amoxicillin = next(m for m in result["removed"] if m["id"] == "amoxicillin")
        reason = next(r for r in amoxicillin["reasons"] if r["rule_id"] == "R03")
        self.assertIn("R02", json.dumps(reason["proof"]))
        self.assertEqual(next(m for m in load_database()["medicines"] if m["id"] == "amoxicillin")["active_ingredients"], ["amoxicillin"])

    def test_ingredient_allergy(self):
        result = screen_patient(patient(allergies=["paracetamol"]))
        self.assertIn("paracetamol", ids(result["removed"]))

    def test_environmental_allergy_does_not_exclude_allergy_medicines(self):
        result = screen_patient(patient(allergies=["pollen"], conditions=["allergic_rhinitis"]))
        self.assertIn("cetirizine", ids(result["allowed"]))

    def test_class_nsaid_hypersensitivity(self):
        result = screen_patient(patient(allergies=["nsaid_hypersensitivity"]))
        self.assertLessEqual({"aspirin", "ibuprofen", "naproxen"}, ids(result["removed"]))

    def test_individual_nsaid_allergy_keeps_cross_reaction_uncertain(self):
        result = screen_patient(patient(allergies=["ibuprofen"]))
        self.assertIn("ibuprofen", ids(result["removed"]))
        self.assertIn("naproxen", ids(result["needs_review"]))

    def test_ulcer_exclusion(self):
        result = screen_patient(patient(conditions=["peptic_ulcer_or_history"]))
        self.assertLessEqual({"aspirin", "ibuprofen", "naproxen"}, ids(result["removed"]))

    def test_caution_is_not_mislabelled_absolute_contraindication(self):
        result = screen_patient(patient(conditions=["kidney_disease"]))
        self.assertIn("paracetamol", ids(result["needs_review"]))
        self.assertNotIn("paracetamol", ids(result["removed"]))

    def test_emergency_overrides_missing_age(self):
        for symptom in ["severe_breathlessness", "sudden_persistent_chest_pain", "sudden_throat_tongue_swelling", "sudden_arm_weakness"]:
            result = screen_patient({"symptoms": [symptom]})
            self.assertEqual(result["status"], "emergency")
            self.assertFalse(result["search_permitted"])
            self.assertEqual(result["allowed"], [])

    def test_generic_chest_pain_requires_assessment(self):
        result = screen_patient(patient(symptoms=["chest_pain"]))
        self.assertEqual(result["triage"], "review_required")
        self.assertFalse(result["search_permitted"])

    def test_antibiotics_require_authorization_and_confirmed_context(self):
        result = screen_patient(patient(symptoms=["cough", "fever"]))
        self.assertLessEqual({"amoxicillin", "doxycycline", "clarithromycin"}, ids(result["needs_review"]))
        authorised = screen_patient(patient(clinician_approved_medicines=["amoxicillin"], conditions=["clinician_confirmed_bacterial_infection"]))
        self.assertIn("amoxicillin", ids(authorised["allowed"]))

    def test_missing_and_out_of_scope_inputs(self):
        for changes in [{"age": None}, {"age": 12}, {"pregnant": True}, {"red_flags_reviewed": False},
                        {"allergies": ["unknown_allergen"]}, {"allergies": ["food_additive"]}]:
            result = screen_patient(patient(**changes))
            self.assertFalse(result["search_permitted"])
            self.assertEqual(result["allowed"], [])

    def test_bad_types_fail_explicitly(self):
        for changes in [{"age": True}, {"allergies": "penicillin"}, {"pregnant": "false"}]:
            with self.assertRaises(ValueError):
                screen_patient(patient(**changes))

    def test_unknown_current_medicine_is_not_assumed_compatible(self):
        result = screen_patient(patient(current_medicines=["unlisted_product"]))
        self.assertEqual(result["allowed"], [])

    def test_current_regimen_interaction_and_duplicate(self):
        result = screen_patient(patient(current_medicines=["ibuprofen"]))
        self.assertIn("naproxen", ids(result["removed"]))
        self.assertIn("ibuprofen", ids(result["removed"]))
        self.assertIn("paracetamol", ids(result["allowed"]))

    def test_proposed_combination_must_be_checked(self):
        result = validate_combination(patient(clinician_approved_medicines=["naproxen"]), ["ibuprofen", "naproxen"])
        self.assertEqual(result["status"], "excluded")

    def test_unknown_proposed_pair_requires_review(self):
        result = validate_combination(patient(), ["paracetamol", "omeprazole"])
        self.assertEqual(result["status"], "needs_review")

    def test_loperamide_bowel_flags(self):
        result = screen_patient(patient(symptoms=["diarrhoea", "abdominal_swelling"]))
        self.assertIn("loperamide", ids(result["removed"]))

    def test_no_mutation(self):
        value = patient(allergies=["penicillin"])
        original = copy.deepcopy(value)
        screen_patient(value)
        self.assertEqual(value, original)

    def test_ucs_matches_exhaustive_subset_reference(self):
        p = patient(symptoms=["fever", "sneezing"], conditions=["allergic_rhinitis"])
        result = find_plan(p, ["fever", "sneezing"])
        self.assertEqual(result["status"], "found_within_model")
        self.assertEqual(set(result["plan"]), {"paracetamol", "cetirizine"})
        candidates = [m for m in screen_patient(p)["allowed"] if {"fever", "sneezing"} & set(m["covers_goals"])]
        costs = []
        for count in range(1, len(candidates) + 1):
            for combo in itertools.combinations(candidates, count):
                if {"fever", "sneezing"} <= {g for m in combo for g in m["covers_goals"]}:
                    if validate_combination(p, [m["id"] for m in combo])["status"] == "eligible_within_model":
                        costs.append(sum(m["demo_cost_units"] + m["demo_burden_units"] for m in combo))
        self.assertEqual(result["objective"], min(costs))

    def test_uncovered_symptom_and_emergency_never_yield_a_plan(self):
        self.assertEqual(find_plan(patient(symptoms=["cough"]), ["cough"])["status"], "no_solution_within_model")
        self.assertEqual(find_plan(patient(symptoms=["sudden_throat_tongue_swelling"]), ["fever"])["status"], "emergency")

    def test_no_solution_and_search_budget_have_distinct_status(self):
        p = patient(allergies=["paracetamol", "nsaid_hypersensitivity"])
        self.assertEqual(find_plan(p, ["fever"])["status"], "no_solution_within_model")
        self.assertEqual(find_plan(patient(), ["fever"], max_expansions=1)["status"], "limit_reached")


if __name__ == "__main__":
    unittest.main()
