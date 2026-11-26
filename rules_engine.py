"""Person 1 API: explicit knowledge, forward chaining and explained exclusions.

Educational adult simulation. An 'allowed' item only passed the implemented
checks. It is not a clinical assurance of safety or a prescription.
"""

import argparse
import itertools
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load_database():
    return json.loads((ROOT / "data/knowledge_base.json").read_text(encoding="utf-8"))


def match_pattern(pattern, fact, bindings):
    if len(pattern) != len(fact):
        return None
    result = dict(bindings)
    for token, value in zip(pattern, fact):
        if token.startswith("?"):
            if token in result and result[token] != value:
                return None
            result[token] = value
        elif token != value:
            return None
    return result


def forward_chain(initial_facts, rules):
    """Positive, finite, function-free rule evaluation until a fixed point.

    Each fact has a first proof containing its premises. This is actual repeated
    inference, so a class allergy can derive an ingredient allergy in one round
    and a medicine exclusion in a later round.
    """
    proofs = dict(initial_facts)
    trace = []
    changed = True
    while changed:
        changed = False
        for rule in rules:
            matches = [({}, [])]
            for pattern in rule["if"]:
                next_matches = []
                for bindings, premises in matches:
                    for fact in list(proofs):
                        updated = match_pattern(pattern, fact, bindings)
                        if updated is not None:
                            next_matches.append((updated, premises + [fact]))
                matches = next_matches
            for bindings, premises in matches:
                conclusion = tuple(bindings.get(t, t) for t in rule["then"])
                if conclusion not in proofs:
                    proof = {"fact": list(conclusion), "rule_id": rule["id"],
                             "description": rule["description"],
                             "premises": [list(p) for p in premises]}
                    proofs[conclusion] = proof
                    trace.append(proof)
                    changed = True
    return proofs, trace


def knowledge_facts(patient, kb):
    facts = {}

    def add(fact, sources=()):
        facts[tuple(fact)] = {"fact": list(fact), "rule_id": None,
                              "source_ids": list(sources), "premises": []}

    for field, predicate in [("symptoms", "has_symptom"), ("allergies", "has_allergy"),
                             ("conditions", "has_condition"), ("current_medicines", "takes")]:
        for value in patient.get(field, []):
            add((predicate, "patient", value))
    for m in kb["medicines"]:
        add(("in_class", m["id"], m["class_id"]), m["source_ids"])
        for ingredient in m["active_ingredients"]:
            add(("contains", m["id"], ingredient), m["source_ids"])
    for allergy in kb["allergies"]:
        kind = allergy["type"]
        sources = allergy.get("source_ids", [])
        if kind == "active_ingredient":
            add(("allergy_ingredient", allergy["id"], allergy["ingredient_id"]), sources)
        if kind == "drug_class":
            add(("allergy_class", allergy["id"], allergy["class_id"]), sources)
        if kind == "review_class":
            add(("allergy_review_class", allergy["id"], allergy["class_id"]), sources)
    for flag in kb["condition_flags"]:
        add(("condition_flag", flag["medicine_id"], flag["condition_id"], flag["status"], flag["id"]), flag["source_ids"])
    for pair in kb["interactions"]:
        for a, b in [(pair["medicine_a"], pair["medicine_b"]), (pair["medicine_b"], pair["medicine_a"])]:
            add(("pair_flag", a, b, pair["status"], pair["id"]), pair["source_ids"])
    for rule in kb["emergency_rules"]:
        for symptom in rule["any_symptom"]:
            add(("emergency_symptom", symptom, rule["id"]), rule["source_ids"])
    return facts


def explanation(fact, proofs):
    proof = proofs[tuple(fact)]
    return {**proof, "premises": [explanation(p, proofs) for p in proof["premises"]]}


def reason(code, text, sources=(), proof=None):
    result = {"rule_id": code, "reason": text, "source_ids": list(sources)}
    if proof:
        result["proof"] = proof
    return result


def validate_patient(patient, kb):
    """Bad types are rejected; incomplete clinical fields become review findings."""
    if not isinstance(patient, dict):
        raise ValueError("Patient must be a JSON object.")
    fields = ["symptoms", "allergies", "conditions", "current_medicines", "clinician_approved_medicines"]
    for field in fields:
        value = patient.get(field, [])
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            raise ValueError(f"{field} must be a list of string identifiers.")
    for field in ["pregnant", "breastfeeding", "trying_to_conceive", "red_flags_reviewed"]:
        if field in patient and patient[field] is not None and type(patient[field]) is not bool:
            raise ValueError(f"{field} must be a boolean or null.")
    age = patient.get("age")
    if age is not None and (type(age) is not int or not 0 <= age <= 120):
        raise ValueError("age must be an integer from 0 to 120, or null.")


def pair_check(a, b, kb):
    medicines = {m["id"]: m for m in kb["medicines"]}
    if a == b:
        return {"status": "excluded", **reason("R06", "Duplicate medicine/ingredient addition.")}
    for item in kb["interactions"]:
        if {a, b} == {item["medicine_a"], item["medicine_b"]}:
            return {"status": item["status"], **reason(item["id"], item["reason"], item["source_ids"])}
    if "macrogol" in (a, b):
        return {"status": "needs_review", **reason("P_MACROGOL", "Administration spacing requires review; this model has no schedule.", ["med_macrogol"])}
    if a not in medicines or b not in medicines:
        return {"status": "needs_review", **reason("P_UNKNOWN", f"Interaction coverage is missing for {a} + {b}.")}
    return {"status": "needs_review", **reason("P_UNKNOWN", f"Pair {a} + {b} has not been assessed in this knowledge base.")}


def screen_patient(patient, kb=None):
    """Return allowed, removed, needs_review, triage and a complete proof trace.

    All medicines are screened, including clinically irrelevant ones. Person 2
    must match allowed candidates to explicit goals and call validate_combination
    for EVERY proposed successor state.
    """
    kb = kb or load_database()
    validate_patient(patient, kb)
    rules = json.loads((ROOT / "data/rules.json").read_text(encoding="utf-8"))
    proofs, trace = forward_chain(knowledge_facts(patient, kb), rules)
    result = {"schema_version": "1.0", "status": "screened", "triage": "no_model_red_flag_detected",
              "search_permitted": True, "allowed": [], "removed": [], "needs_review": [],
              "patient_findings": [], "trace": trace,
              "notice": kb["metadata"]["purpose"],
              "coverage_notice": kb["metadata"]["clinical_coverage"]}
    emergency = [f for f in proofs if f[0] == "emergency"]
    if emergency:
        result.update(status="emergency", triage="emergency", search_permitted=False,
                      message="Seek emergency medical assistance now. Call the local emergency service. Medicine optimization is paused.")
        result["patient_findings"] = [reason(f[2], "Emergency symptom: " + f[3], proof=explanation(f, proofs)) for f in emergency]
        return result

    findings = result["patient_findings"]
    required = ["age", "symptoms", "allergies", "conditions", "current_medicines",
                "pregnant", "breastfeeding", "trying_to_conceive", "red_flags_reviewed"]
    missing = [f for f in required if f not in patient or patient[f] is None]
    if missing:
        findings.append(reason("INPUT_MISSING", "Required patient fields missing: " + ", ".join(missing)))
    if patient.get("age") is not None and patient["age"] < 18:
        findings.append(reason("SCOPE_AGE", "Children are outside this adult teaching model."))
    if any(patient.get(f) is True for f in ["pregnant", "breastfeeding", "trying_to_conceive"]):
        findings.append(reason("SCOPE_PREGNANCY", "Individual pregnancy/breastfeeding assessment is outside this prototype; this is not a universal contraindication."))
    if patient.get("red_flags_reviewed") is not True:
        findings.append(reason("INPUT_TRIAGE", "The limited red-flag checklist has not been reviewed."))
    catalogs = {"symptoms": {s["id"] for s in kb["symptoms"]},
                "allergies": {a["id"] for a in kb["allergies"]},
                "conditions": {c["id"] for c in kb["conditions"]} | set(kb["risk_factors"]),
                "clinician_approved_medicines": {m["id"] for m in kb["medicines"]}}
    for field, known in catalogs.items():
        unknown = set(patient.get(field, [])) - known
        if unknown:
            findings.append(reason("INPUT_UNKNOWN", f"Unrecognised {field}: " + ", ".join(sorted(unknown))))
    if "food_additive" in patient.get("allergies", []):
        findings.append(reason("SCOPE_EXCIPIENT", "The exact product/excipient list needs review."))
    if "chest_pain" in patient.get("symptoms", []):
        findings.append(reason("TRIAGE_CHEST_REVIEW", "Chest pain needs medical assessment; clarify emergency features before medicine selection.", ["em_chest"]))
    if "dental_abscess" in patient.get("conditions", []):
        findings.append(reason("TRIAGE_DENTIST", "A dental abscess needs urgent dental assessment.", ["condition_dental_abscess"]))
    if {"blood_in_stool", "fever"} <= set(patient.get("symptoms", [])):
        findings.append(reason("TRIAGE_BLOODY_DIARRHOEA", "Blood in stool with fever needs medical assessment.", ["loperamide_suitability"]))
    if findings:
        result.update(status="needs_review", triage="review_required", search_permitted=False)

    flags = {f["id"]: f for f in kb["condition_flags"]}
    interactions = {i["id"]: i for i in kb["interactions"]}
    current = set(patient.get("current_medicines", []))
    conditions = set(patient.get("conditions", []))
    approved = set(patient.get("clinician_approved_medicines", []))
    symptoms = set(patient.get("symptoms", []))
    for medicine in kb["medicines"]:
        drug = medicine["id"]
        blocked, review = [], list(findings)
        for fact in proofs:
            kind = fact[0]
            if len(fact) < 3 or fact[1:3] != ("patient", drug):
                continue
            proof = explanation(fact, proofs)
            if kind == "excluded_allergy":
                blocked.append(reason("R03", "Recorded ingredient/class allergy: " + fact[3], medicine["source_ids"], proof))
            elif kind == "duplicate_ingredient":
                blocked.append(reason("R06", f"Additional {drug} duplicates ingredient {fact[4]} in current medicine {fact[3]}; review the existing regimen separately.", medicine["source_ids"], proof))
            elif kind in ["condition_decision", "interaction_decision"]:
                item = flags[fact[-1]] if kind == "condition_decision" else interactions[fact[-1]]
                entry = reason(item["id"], item["reason"], item["source_ids"], proof)
                if item["status"] == "excluded":
                    blocked.append(entry)
                if item["status"] == "needs_review":
                    review.append(entry)
            elif kind == "class_review":
                review.append(reason("R07", "Recorded reaction to a related drug class needs review.", ["med_omeprazole"], proof))
        # A single ingredient NSAID reaction is not automatically equated with
        # confirmed cross-reactive NSAID hypersensitivity.
        if medicine["class_id"] == "nsaid":
            nsaid_allergies = {"ibuprofen", "naproxen", "aspirin"} & set(patient.get("allergies", []))
            if nsaid_allergies - {drug}:
                review.append(reason("P_NSAID_CROSS_REACTION", "Reaction to another NSAID needs an individual cross-reactivity assessment.", medicine["source_ids"]))
        for existing in sorted(current - {drug}):
            pair = pair_check(drug, existing, kb)
            if pair["rule_id"] in ["P_UNKNOWN", "P_MACROGOL"]:
                review.append(pair)
        if medicine["requires_clinician_authorization"] and drug not in approved:
            review.append(reason("P_AUTHORIZATION", "Clinician authorization for this candidate is required in the teaching model."))
        guard = set(medicine["requires_any_confirmed_condition"])
        if guard and not guard.intersection(conditions):
            review.append(reason("P_INDICATION", "Required confirmed context is missing: " + " or ".join(sorted(guard))))
        if drug == "loperamide" and symptoms.intersection({"constipation", "abdominal_swelling"}):
            blocked.append(reason("P_LOPERAMIDE_BOWEL", "Constipation or a swollen abdomen excludes automatic loperamide selection.", ["loperamide_suitability"]))
        if drug == "bisacodyl":
            review.append(reason("P_TREATMENT_SEQUENCE", "Prior constipation treatments and suitability require review.", ["med_bisacodyl"]))
        item = {**medicine, "status": "eligible_within_model", "reasons": []}
        if blocked:
            item.update(status="excluded", reasons=blocked + review)
            result["removed"].append(item)
        elif review:
            item.update(status="needs_review", reasons=review)
            result["needs_review"].append(item)
        else:
            result["allowed"].append(item)
    return result


def validate_combination(patient, selected_ids, kb=None):
    """Used by Person 2 on every UCS successor, not just on the final answer."""
    kb = kb or load_database()
    if not isinstance(selected_ids, list) or any(not isinstance(x, str) for x in selected_ids):
        raise ValueError("selected_ids must be a list of medicine IDs.")
    screened = screen_patient(patient, kb)
    if not screened["search_permitted"]:
        return {"status": screened["status"], "reasons": screened["patient_findings"]}
    allowed = {m["id"] for m in screened["allowed"]}
    rejected = [m for m in screened["removed"] + screened["needs_review"] if m["id"] in selected_ids]
    issues = [{"medicine_id": m["id"], "status": m["status"], "reasons": m["reasons"]} for m in rejected]
    for drug in set(selected_ids) - allowed - {m["id"] for m in rejected}:
        issues.append({"status": "needs_review", **reason("P_UNKNOWN_MEDICINE", "Unknown medicine: " + drug)})
    for a, b in itertools.combinations(selected_ids, 2):
        pair = pair_check(a, b, kb)
        if pair["status"] != "compatible_within_scope":
            issues.append({"medicines": [a, b], **pair})
    status = "eligible_within_model"
    if issues:
        status = "needs_review"
    if any(item["status"] == "excluded" for item in issues):
        status = "excluded"
    return {"status": status, "reasons": issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patient", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    patient = json.loads(args.patient.read_text(encoding="utf-8"))
    payload = json.dumps(screen_patient(patient), ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload)


if __name__ == "__main__":
    main()
