"""Export human-readable tables, source register and reproducible input cases."""

import csv
import json
from pathlib import Path

from rules_engine import load_database, screen_patient
from ucs_reference import find_plan

ROOT = Path(__file__).resolve().parent


def export():
    kb = load_database()
    for name in ["conditions", "condition_flags", "interactions", "allergies"]:
        rows = kb[name]
        fields = list(dict.fromkeys(key for row in rows for key in row))
        with (ROOT / "data" / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({key: "; ".join(value) if isinstance(value, list) else value for key, value in row.items()})
    base = {"age": 30, "symptoms": ["fever"], "allergies": [], "conditions": [],
            "current_medicines": [], "pregnant": False, "breastfeeding": False,
            "trying_to_conceive": False, "red_flags_reviewed": True,
            "clinician_approved_medicines": []}
    cases = {
        "healthy_adult": {},
        "penicillin_allergy": {"allergies": ["penicillin"]},
        "ulcer_history": {"conditions": ["peptic_ulcer_or_history"]},
        "current_nsaid": {"current_medicines": ["ibuprofen"]},
        "emergency": {"symptoms": ["sudden_throat_tongue_swelling"], "age": None},
        "no_solution": {"allergies": ["paracetamol", "nsaid_hypersensitivity"]},
        "unknown_pair": {"current_medicines": ["omeprazole"]},
        "allergy_and_fever": {"symptoms": ["fever", "sneezing"], "conditions": ["allergic_rhinitis"]},
        "kidney_review": {"conditions": ["kidney_disease"]},
        "missing_patient_data": {"age": None},
    }
    summaries = []
    for name, updates in cases.items():
        patient = {**base, **updates}
        (ROOT / "examples" / (name + ".json")).write_text(json.dumps(patient, indent=2), encoding="utf-8")
        result = screen_patient(patient)
        summaries.append({"case": name, "status": result["status"], "triage": result["triage"],
                          "allowed": [m["id"] for m in result["allowed"]],
                          "removed": [m["id"] for m in result["removed"]],
                          "needs_review": [m["id"] for m in result["needs_review"]]})
        if name == "penicillin_allergy":
            (ROOT / "examples/full_screening_response.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (ROOT / "examples/expected_summaries.json").write_text(json.dumps(summaries, indent=2), encoding="utf-8")
    plan = find_plan({**base, **cases["allergy_and_fever"]}, ["fever", "sneezing"])
    (ROOT / "examples/ucs_example_result.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    text = ["# Source register", "", "Consulted on 2026-11-23. Selected facts were manually paraphrased and structured for education. No clinical validation has been performed.", "",
            "## External databases", "",
            "- [DailyMed Web Services](https://dailymed.nlm.nih.gov/dailymed/app-support-web-services.cfm) provides a public API for SPL label information.",
            "- [openFDA Drug Labeling](https://open.fda.gov/apis/drug/label/) provides JSON label sections. Its official guidance says not to rely on it for medical-care decisions.",
            "- [RxNav APIs](https://www.lhncbc.nlm.nih.gov/RxNav/APIs/index.html) provide drug terminology and identifier services.",
            "- [RxNav FAQs](https://lhncbc.nlm.nih.gov/RxNav/information/FAQs.html) confirm drug interaction features ended on 2024-01-02.",
            "", "## Evidence register", "", "| Source ID | Page | Access date |", "|---|---|---|"]
    for src in kb["sources"]:
        text.append(f'| {src["id"]} | [{src["title"]}]({src["url"]}) | {src["accessed_on"]} |')
    (ROOT / "SOURCES.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    print(f"Exported {len(cases)} cases; UCS result {plan['status']} with objective {plan.get('objective')}.")


if __name__ == "__main__":
    export()
