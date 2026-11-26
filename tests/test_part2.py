"""Tests for Person 2: UCS search + integration with the rule engine."""

import itertools
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rules_engine import load_database, screen_patient, validate_combination  # noqa: E402
from ucs_search import bfs_treatment, find_treatment, step_cost  # noqa: E402

KB = load_database()


def example(name):
    return json.loads((ROOT / "examples" / f"{name}.json").read_text(encoding="utf-8"))


def brute_force_cost(patient, goals, weight=1):
    """Cheapest valid combination by trying every subset (only for checking UCS)."""
    allowed = {m["id"]: m for m in screen_patient(patient, KB)["allowed"]}
    best = None
    for k in range(1, 4):
        for combo in itertools.combinations(sorted(allowed), k):
            covered = {g for d in combo for g in allowed[d]["covers_goals"]}
            if not set(goals) <= covered:
                continue
            if validate_combination(patient, list(combo), KB)["status"] != "eligible_within_model":
                continue
            cost = sum(step_cost(allowed[d], weight) for d in combo)
            best = cost if best is None else min(best, cost)
    return best


class TestUCS(unittest.TestCase):
    def test_reference_example(self):
        r = find_treatment(example("allergy_and_fever"), kb=KB)
        self.assertEqual(r["status"], "found_within_model")
        self.assertEqual(r["plan"], ["cetirizine", "paracetamol"])
        self.assertEqual(r["cost"], 8)

    def test_optimal_against_brute_force(self):
        base = example("healthy_adult")
        for weight in (0, 1, 2):
            for goals in (["fever"], ["headache"], ["fever", "muscle_pain"],
                          ["constipation"], ["heartburn", "headache"]):
                r = find_treatment(dict(base, symptoms=goals), weight=weight, kb=KB)
                expected = brute_force_cost(base, goals, weight)
                if expected is None:
                    self.assertIsNone(r["plan"])
                else:
                    self.assertEqual(r["cost"], expected, (goals, weight))

    def test_cheapest_single_medicine_wins(self):
        # fever: paracetamol (2 + 1) beats ibuprofen (3 + 3)
        r = find_treatment(dict(example("healthy_adult"), symptoms=["fever"]), kb=KB)
        self.assertEqual(r["plan"], ["paracetamol"])

    def test_plan_is_always_a_valid_combination(self):
        for name in ["allergy_and_fever", "penicillin_allergy", "ulcer_history", "current_nsaid"]:
            p = example(name)
            r = find_treatment(p, kb=KB)
            if r["plan"]:
                self.assertEqual(validate_combination(p, r["plan"], KB)["status"],
                                 "eligible_within_model")

    def test_removed_medicine_never_proposed(self):
        p = example("penicillin_allergy")
        removed = {m["id"] for m in screen_patient(p, KB)["removed"]}
        r = find_treatment(p, kb=KB)
        self.assertFalse(removed & set(r["plan"] or []))

    def test_emergency_stops_search(self):
        r = find_treatment(example("emergency"), kb=KB)
        self.assertEqual(r["status"], "emergency")
        self.assertIsNone(r["plan"])

    def test_missing_data_pauses_search(self):
        r = find_treatment(example("missing_patient_data"), kb=KB)
        self.assertEqual(r["status"], "needs_review")
        self.assertIsNone(r["plan"])

    def test_uncovered_goal_is_reported_not_hidden(self):
        p = dict(example("healthy_adult"), symptoms=["fever", "cough"])
        r = find_treatment(p, kb=KB)
        self.assertIn("cough", r["uncovered_goals"])
        self.assertEqual(r["plan"], ["paracetamol"])

    def test_no_solution(self):
        r = find_treatment(example("no_solution"), kb=KB)
        self.assertEqual(r["status"], "no_solution_within_model")
        self.assertIsNone(r["plan"])

    def test_bfs_never_cheaper_than_ucs(self):
        p = example("allergy_and_fever")
        self.assertGreaterEqual(bfs_treatment(p, kb=KB)["cost"], find_treatment(p, kb=KB)["cost"])

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            find_treatment(example("healthy_adult"), weight=-1, kb=KB)
        with self.assertRaises(ValueError):
            find_treatment(example("healthy_adult"), goals=["not_a_goal"], kb=KB)


if __name__ == "__main__":
    unittest.main()
