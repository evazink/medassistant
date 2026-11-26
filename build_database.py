"""Build the small, source-linked teaching knowledge base and SQLite exports."""

import csv
import itertools
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
NHS = "https://www.nhs.uk/"
DATE = "2026-11-23"


def build():
    DATA.mkdir(exist_ok=True)
    sources = {}

    def source(key, path, title):
        sources[key] = {"id": key, "title": title, "url": NHS + path,
                        "accessed_on": DATE, "publisher": "NHS", "language": "en"}
        return key

    # Prices and penalties are arbitrary teaching units, never market prices or
    # clinical estimates of adverse-event probabilities.
    rows = [
        ("paracetamol", "Paracetamol", "analgesic", "fever headache sore_throat toothache", 2, 1, False, "oral"),
        ("ibuprofen", "Ibuprofen", "nsaid", "fever headache toothache muscle_pain period_pain", 3, 3, False, "oral"),
        ("naproxen", "Naproxen", "nsaid", "muscle_pain period_pain", 4, 3, True, "oral"),
        ("aspirin", "Aspirin (acetylsalicylic acid)", "nsaid", "headache", 2, 4, False, "oral_pain_relief_only"),
        ("cetirizine", "Cetirizine", "antihistamine", "sneezing allergic_runny_nose itchy_eyes hives", 3, 2, False, "oral"),
        ("loratadine", "Loratadine", "antihistamine", "sneezing allergic_runny_nose itchy_eyes hives", 4, 1, False, "oral"),
        ("fexofenadine", "Fexofenadine", "antihistamine", "sneezing allergic_runny_nose itchy_eyes hives", 5, 1, False, "oral"),
        ("omeprazole", "Omeprazole", "ppi", "heartburn", 4, 2, False, "oral"),
        ("pantoprazole", "Pantoprazole", "ppi", "heartburn", 5, 2, False, "oral"),
        ("loperamide", "Loperamide", "antidiarrhoeal", "diarrhoea", 3, 2, False, "oral"),
        ("macrogol", "Macrogol", "osmotic_laxative", "constipation", 5, 2, False, "oral"),
        ("lactulose", "Lactulose", "osmotic_laxative", "constipation", 4, 2, False, "oral"),
        ("senna", "Senna", "stimulant_laxative", "constipation", 3, 3, False, "oral"),
        ("bisacodyl", "Bisacodyl", "stimulant_laxative", "constipation", 3, 3, False, "oral_tablet"),
        ("amoxicillin", "Amoxicillin", "penicillin", "", 5, 3, True, "oral"),
        ("doxycycline", "Doxycycline", "tetracycline", "", 6, 3, True, "oral"),
        ("clarithromycin", "Clarithromycin", "macrolide", "", 7, 4, True, "oral"),
        ("salbutamol", "Salbutamol", "bronchodilator", "wheeze", 6, 3, True, "inhaled"),
        ("metformin", "Metformin", "biguanide", "", 5, 3, True, "oral"),
        ("amlodipine", "Amlodipine", "calcium_channel_blocker", "", 4, 3, True, "oral"),
    ]
    paths = {name: f"medicines/{name}/" for name, *_ in rows}
    paths.update(paracetamol="medicines/paracetamol-for-adults/",
                 ibuprofen="medicines/ibuprofen-for-adults/",
                 salbutamol="medicines/salbutamol-inhaler/about-salbutamol-inhalers/",
                 bisacodyl="medicines/bisacodyl/about-bisacodyl/",
                 amoxicillin="medicines/amoxicillin/about-amoxicillin/",
                 clarithromycin="medicines/clarithromycin/about-clarithromycin/",
                 pantoprazole="medicines/pantoprazole/about-pantoprazole/")
    medicines = []
    for name, display_name, group, goals, cost, penalty, rx, route in rows:
        src = source("med_" + name, paths[name], "Medicine information: " + name)
        guard = []
        if group == "antihistamine":
            guard = ["allergic_rhinitis", "urticaria"]
        if name == "salbutamol":
            guard = ["asthma"]
        medicines.append({
            "id": name, "name_en": display_name,
            "active_ingredients": [name], "class_id": group, "route": route,
            "covers_goals": goals.split(), "requires_any_confirmed_condition": guard,
            "requires_clinician_authorization": rx,
            "demo_cost_units": cost, "demo_burden_units": penalty,
            "source_ids": [src], "dose": None,
            "scope_note": "Generic ingredient record; product excipients and doses are not modelled."
        })
    med = {m["id"]: m for m in medicines}
    for name in ["amoxicillin", "doxycycline", "clarithromycin"]:
        med[name]["covers_goals"] = ["clinician_selected_antibiotic"]
        med[name]["requires_any_confirmed_condition"] = ["clinician_confirmed_bacterial_infection"]
    med["metformin"]["covers_goals"] = ["clinician_selected_glucose_control"]
    med["metformin"]["requires_any_confirmed_condition"] = ["type_2_diabetes"]
    med["amlodipine"]["covers_goals"] = ["clinician_selected_bp_control"]
    med["amlodipine"]["requires_any_confirmed_condition"] = ["hypertension"]
    med["macrogol"]["scope_note"] += " Electrolytes vary by product; kidney/heart disease requires review."
    med["bisacodyl"]["scope_note"] += " Earlier constipation treatments need assessment."
    med["aspirin"]["scope_note"] += " This candidate means pain-relief use, not low-dose antiplatelet treatment."

    detail_paths = {
        "amoxicillin_suitability": "medicines/amoxicillin/who-can-and-cannot-take-amoxicillin/",
        "cetirizine_suitability": "medicines/cetirizine/who-can-and-cannot-take-cetirizine/",
        "loratadine_suitability": "medicines/loratadine/who-can-and-cannot-take-loratadine/",
        "fexofenadine_suitability": "medicines/fexofenadine/who-can-and-cannot-take-fexofenadine/",
        "loperamide_suitability": "medicines/loperamide/who-can-and-cannot-take-loperamide/",
        "bisacodyl_suitability": "medicines/bisacodyl/who-can-and-cannot-take-bisacodyl/",
        "pantoprazole_suitability": "medicines/pantoprazole/who-can-and-cannot-take-pantoprazole/",
        "clarithromycin_suitability": "medicines/clarithromycin/who-can-and-cannot-take-clarithromycin/",
        "clarithromycin_interactions": "medicines/clarithromycin/taking-clarithromycin-with-other-medicines-and-herbal-supplements/",
        "salbutamol_suitability": "medicines/salbutamol-inhaler/who-can-and-cannot-use-salbutamol-inhalers/",
        "cetirizine_combinations": "medicines/cetirizine/common-questions-about-cetirizine/",
        "antibiotics": "medicines/antibiotics/",
    }
    for key, path in detail_paths.items():
        source(key, path, key.replace("_", " ").capitalize())

    symptom_labels = {
        "fever": "Fever", "headache": "Headache",
        "sore_throat": "Sore throat", "toothache": "Toothache",
        "muscle_pain": "Muscle pain", "period_pain": "Period pain",
        "cough": "Cough", "runny_nose": "Runny nose of unconfirmed cause",
        "sneezing": "Sneezing", "allergic_runny_nose": "Allergic runny nose",
        "itchy_eyes": "Itchy eyes", "hives": "Urticaria (hives)", "heartburn": "Heartburn",
        "constipation": "Constipation", "diarrhoea": "Diarrhoea", "wheeze": "Wheeze",
        "nausea": "Nausea", "vomiting": "Vomiting", "fatigue": "Fatigue",
        "thirst": "Thirst", "frequent_urination": "Frequent urination",
        "light_sensitivity": "Light sensitivity", "blood_in_stool": "Blood in stool",
        "abdominal_swelling": "Abdominal swelling", "chest_pain": "Chest pain",
        "sudden_persistent_chest_pain": "Sudden persistent chest pain",
        "severe_breathlessness": "Severe breathlessness",
        "sudden_throat_tongue_swelling": "Sudden throat or tongue swelling",
        "sudden_face_droop": "Sudden facial droop",
        "sudden_arm_weakness": "Sudden arm weakness",
        "sudden_speech_problem": "Sudden speech difficulty"
    }
    symptoms = [{"id": key, "label_en": value} for key, value in symptom_labels.items()]
    condition_rows = [
        ("common_cold", "Common cold", "conditions/common-cold/", "runny_nose sneezing sore_throat cough fever", "Supportive symptom relief only; antibiotics do not treat a viral cold."),
        ("influenza", "Influenza (flu)", "conditions/flu/", "fever headache muscle_pain cough fatigue", "The prototype does not decide eligibility for antiviral treatment."),
        ("allergic_rhinitis", "Allergic rhinitis", "conditions/hay-fever/", "sneezing allergic_runny_nose itchy_eyes", "Confirmed context for allergy-symptom goals."),
        ("urticaria", "Urticaria (hives)", "conditions/hives/", "hives", "Emergency red flags take priority over skin-symptom relief."),
        ("gord", "Gastro-oesophageal reflux disease (GORD)", "conditions/heartburn-and-acid-reflux/", "heartburn", "Chest pain is assessed before a reflux candidate is considered."),
        ("constipation", "Constipation", "conditions/constipation/", "constipation", "A symptom/condition entry, not proof of a cause."),
        ("acute_diarrhoea", "Acute diarrhoea", "symptoms/diarrhoea-and-vomiting/", "diarrhoea nausea vomiting", "Hydration and evaluation are not represented by medicine coverage."),
        ("migraine", "Migraine", "conditions/migraine/", "headache nausea light_sensitivity", "No migraine diagnosis is inferred from these symptoms."),
        ("asthma", "Asthma", "conditions/asthma/", "wheeze cough", "Salbutamol requires clinician authorization; it is not a complete asthma regimen."),
        ("type_2_diabetes", "Type 2 diabetes", "conditions/type-2-diabetes/", "thirst frequent_urination fatigue", "Clinician-established diagnosis and medication authorization required."),
        ("hypertension", "Hypertension", "conditions/high-blood-pressure/", "", "Often has no symptoms; symptoms do not establish this diagnosis."),
        ("dental_abscess", "Dental abscess", "conditions/dental-abscess/", "toothache fever", "Urgent dental assessment; medicine selection is paused.")
    ]
    conditions = []
    for key, label, path, signs, note in condition_rows:
        src = source("condition_" + key, path, label)
        conditions.append({"id": key, "name_en": label,
                           "associated_symptoms": signs.split(), "source_ids": [src],
                           "note": note, "diagnostic_rule": False})
    conditions.append({"id": "clinician_confirmed_bacterial_infection",
                       "name_en": "Clinician-confirmed bacterial infection",
                       "associated_symptoms": [], "source_ids": ["antibiotics"],
                       "note": "Clinician-entered context, not a diagnosis inferred by this app.",
                       "diagnostic_rule": False})

    emergency_sources = {
        "em_anaphylaxis": "conditions/anaphylaxis/", "em_chest": "symptoms/chest-pain/",
        "em_breathing": "symptoms/shortness-of-breath/", "em_stroke": "conditions/stroke/symptoms/"
    }
    for key, path in emergency_sources.items():
        source(key, path, key.replace("_", " "))
    emergency = [
        {"id": "E01", "any_symptom": ["sudden_throat_tongue_swelling"], "source_ids": ["em_anaphylaxis"], "reason": "Sudden throat/tongue swelling is an emergency red flag."},
        {"id": "E02", "any_symptom": ["severe_breathlessness"], "source_ids": ["em_breathing"], "reason": "Severe difficulty breathing is an emergency red flag."},
        {"id": "E03", "any_symptom": ["sudden_persistent_chest_pain"], "source_ids": ["em_chest"], "reason": "Sudden persistent chest pain is an emergency red flag."},
        {"id": "E04", "any_symptom": ["sudden_face_droop", "sudden_arm_weakness", "sudden_speech_problem"], "source_ids": ["em_stroke"], "reason": "A sudden FAST-type neurological sign requires emergency assessment."}
    ]

    # These entries deliberately distinguish a conservative model exclusion from
    # a caution requiring professional review. Sources may say 'may not be suitable'.
    flags = []

    def flag(drugs, condition_ids, status, reason, src):
        for drug in drugs.split():
            for condition in condition_ids.split():
                flags.append({"id": f"C{len(flags)+1:03}", "medicine_id": drug,
                              "condition_id": condition, "status": status,
                              "reason": reason, "source_ids": [src or "med_" + drug],
                              "interpretation": "Conservative teaching decision; source wording and clinical context may differ."})

    for drug in ["ibuprofen", "naproxen", "aspirin"]:
        flag(drug, "peptic_ulcer_or_history", "excluded", "Ulcer history: excluded from automatic selection in this model.", None)
        flag(drug, "kidney_disease liver_disease asthma bleeding_disorder heart_disease", "needs_review", "This condition requires an individual NSAID assessment.", None)
    flag("paracetamol", "kidney_disease liver_disease alcohol_dependence", "needs_review", "Suitability and dosing need professional review.", "med_paracetamol")
    flag("cetirizine", "kidney_disease epilepsy urinary_retention", "needs_review", "Patient factor requires review before cetirizine selection.", "cetirizine_suitability")
    flag("loratadine", "severe_liver_failure epilepsy", "needs_review", "Patient factor requires review before loratadine selection.", "loratadine_suitability")
    flag("fexofenadine", "kidney_disease liver_disease heart_disease", "needs_review", "Patient factor requires review before fexofenadine selection.", "fexofenadine_suitability")
    flag("omeprazole", "kidney_disease liver_disease osteoporosis", "needs_review", "Patient factor requires review before omeprazole selection.", "med_omeprazole")
    flag("pantoprazole", "liver_disease low_b12", "needs_review", "Patient factor requires review before pantoprazole selection.", "pantoprazole_suitability")
    flag("loperamide", "antibiotic_associated_severe_diarrhoea active_ulcerative_colitis bowel_obstruction", "excluded", "This bowel history excludes automatic loperamide selection.", "loperamide_suitability")
    flag("loperamide", "liver_disease diarrhoea_over_48h", "needs_review", "This history requires assessment before loperamide use.", "loperamide_suitability")
    flag("macrogol", "kidney_disease heart_disease crohns_disease sodium_restriction potassium_restriction", "needs_review", "Bowel condition or product electrolyte content needs review.", "med_macrogol")
    flag("lactulose", "galactosaemia bowel_obstruction", "excluded", "Excluded from automatic laxative selection under this condition.", "med_lactulose")
    flag("lactulose", "crohns_disease lactose_intolerance", "needs_review", "Bowel condition or formulation sugar content needs review.", "med_lactulose")
    flag("senna", "bowel_obstruction", "excluded", "Bowel obstruction excludes automatic laxative selection.", "med_senna")
    flag("senna", "kidney_disease heart_disease crohns_disease", "needs_review", "This condition requires review before senna selection.", "med_senna")
    flag("bisacodyl", "bowel_obstruction", "excluded", "Bowel obstruction excludes automatic laxative selection.", "bisacodyl_suitability")
    flag("bisacodyl", "dehydration crohns_disease active_ulcerative_colitis", "needs_review", "This condition requires review before bisacodyl selection.", "bisacodyl_suitability")
    flag("amoxicillin", "kidney_disease liver_disease glandular_fever", "needs_review", "This history requires review before amoxicillin selection.", "amoxicillin_suitability")
    flag("doxycycline", "kidney_disease liver_disease lupus myasthenia_gravis alcohol_dependence", "needs_review", "This history requires review before doxycycline selection.", "med_doxycycline")
    flag("clarithromycin", "arrhythmia low_potassium low_magnesium myasthenia_gravis kidney_disease liver_disease", "needs_review", "This history requires review before clarithromycin selection.", "clarithromycin_suitability")
    flag("salbutamol", "heart_disease hyperthyroidism low_potassium type_2_diabetes", "needs_review", "This history requires review before salbutamol selection.", "salbutamol_suitability")
    flag("metformin", "kidney_disease liver_disease heart_failure severe_infection alcohol_dependence", "needs_review", "This history requires review before metformin selection.", "med_metformin")
    flag("amlodipine", "low_blood_pressure heart_failure recent_heart_attack heart_valve_disease", "needs_review", "This history requires review before amlodipine selection.", "med_amlodipine")

    interactions = []

    def pair(a, b, status, reason, src):
        interactions.append({"id": f"I{len(interactions)+1:03}", "medicine_a": a,
                             "medicine_b": b, "status": status, "reason": reason,
                             "source_ids": [src], "symmetric": True})

    for a, b in itertools.combinations(["ibuprofen", "naproxen", "aspirin"], 2):
        pair(a, b, "excluded", "Concurrent NSAIDs are excluded from automatic selection.", "med_ibuprofen" if "ibuprofen" in (a, b) else "med_naproxen")
    for a, b in itertools.combinations(["cetirizine", "loratadine", "fexofenadine"], 2):
        pair(a, b, "needs_review", "Two antihistamines require a clinician's recommendation.", "cetirizine_combinations")
    pair("omeprazole", "pantoprazole", "needs_review", "Overlapping acid-suppression therapy requires prescription review.", "med_omeprazole")
    pair("ibuprofen", "metformin", "needs_review", "NSAID use with metformin needs professional review.", "med_metformin")
    pair("ibuprofen", "amlodipine", "needs_review", "NSAID use with blood-pressure treatment needs professional review.", "med_ibuprofen")
    for a in ["ibuprofen", "naproxen", "paracetamol", "doxycycline", "clarithromycin", "omeprazole"]:
        src = {"clarithromycin": "clarithromycin_interactions"}.get(a, "med_" + a)
        pair(a, "warfarin", "needs_review", "Combination with warfarin needs professional review; no automatic dosing decision.", src)
    pair("omeprazole", "clopidogrel", "needs_review", "This listed interaction requires prescription review.", "med_omeprazole")
    for b in ["simvastatin", "atorvastatin", "colchicine", "digoxin", "domperidone"]:
        pair("clarithromycin", b, "needs_review", "This listed interaction requires prescription review.", "clarithromycin_interactions")
    for a, b, src in [("paracetamol", "ibuprofen", "med_paracetamol"),
                       ("paracetamol", "cetirizine", "cetirizine_combinations"),
                       ("ibuprofen", "cetirizine", "cetirizine_combinations")]:
        pair(a, b, "compatible_within_scope", "Source allows co-use; individual checks and product instructions still apply.", src)

    risk_ids = sorted({f["condition_id"] for f in flags})
    allergies = [{"id": name, "type": "active_ingredient", "ingredient_id": name,
                  "label_en": med[name]["name_en"]} for name in med]
    allergies += [
        {"id": "penicillin", "type": "drug_class", "class_id": "penicillin", "label_en": "Penicillins", "source_ids": ["amoxicillin_suitability"]},
        {"id": "nsaid_hypersensitivity", "type": "drug_class", "class_id": "nsaid", "label_en": "Confirmed NSAID hypersensitivity", "source_ids": ["med_ibuprofen", "med_naproxen", "med_aspirin"]},
        {"id": "ppi_hypersensitivity", "type": "review_class", "class_id": "ppi", "label_en": "Recorded reaction to a proton pump inhibitor", "source_ids": ["med_omeprazole"]},
        {"id": "pollen", "type": "environmental", "label_en": "Pollen"},
        {"id": "food_additive", "type": "excipient_unknown", "label_en": "Food additive or medicine excipient"}
    ]
    # A recognised symptom with no medicine remains an explicit unsatisfied goal.
    # It must not disappear from Person 2's coverage target.
    ordinary_symptoms = set(symptom_labels) - {
        "chest_pain", "sudden_persistent_chest_pain", "severe_breathlessness",
        "sudden_throat_tongue_swelling", "sudden_face_droop", "sudden_arm_weakness",
        "sudden_speech_problem", "blood_in_stool", "abdominal_swelling"
    }
    goals = sorted(ordinary_symptoms | {goal for m in medicines for goal in m["covers_goals"]})
    kb = {"metadata": {"version": "1.1", "language": "en", "created_on": DATE,
                       "purpose": "Adult educational simulation, not clinically validated prescribing software.",
                       "population": "Adults >=18; pregnancy/breastfeeding/trying to conceive require review.",
                       "cost_basis": "Invented nonnegative teaching units; no currency or clinical risk interpretation.",
                       "clinical_coverage": "Selected cautions only. No dose, duration, excipient, lab or exhaustive interaction validation.",
                       "missing_interaction_policy": "needs_review", "absence_of_rule_is_not_proof_of_safety": True},
          "medicines": medicines, "symptoms": symptoms, "conditions": conditions,
          "risk_factors": risk_ids, "allergies": allergies, "goals": goals,
          "condition_flags": flags, "interactions": interactions,
          "emergency_rules": emergency, "sources": list(sources.values())}
    (DATA / "knowledge_base.json").write_text(json.dumps(kb, ensure_ascii=False, indent=2), encoding="utf-8")
    with (DATA / "medicines_20.csv").open("w", encoding="utf-8-sig", newline="") as out:
        fields = ["id", "name_en", "active_ingredients", "class_id", "route", "covers_goals", "requires_clinician_authorization", "demo_cost_units", "demo_burden_units", "source_url"]
        writer = csv.DictWriter(out, fields)
        writer.writeheader()
        for m in medicines:
            row = {key: m[key] for key in fields if key in m}
            row["active_ingredients"] = "; ".join(m["active_ingredients"])
            row["covers_goals"] = "; ".join(m["covers_goals"])
            row["source_url"] = sources[m["source_ids"][0]]["url"]
            writer.writerow(row)
    dbpath = DATA / "medlogic.sqlite"
    temporary = DATA / "medlogic.tmp.sqlite"
    temporary.unlink(missing_ok=True)
    with sqlite3.connect(temporary) as conn:
        conn.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE sources(id TEXT PRIMARY KEY, title TEXT, url TEXT, accessed_on TEXT);
            CREATE TABLE medicines(id TEXT PRIMARY KEY, name_en TEXT, class_id TEXT, route TEXT, clinician_authorization INTEGER, demo_cost INTEGER, demo_burden INTEGER);
            CREATE TABLE medicine_details(id TEXT PRIMARY KEY REFERENCES medicines(id), record_json TEXT);
            CREATE TABLE symptoms(id TEXT PRIMARY KEY, label_en TEXT);
            CREATE TABLE conditions(id TEXT PRIMARY KEY, name_en TEXT, note TEXT);
            CREATE TABLE allergies(id TEXT PRIMARY KEY, record_json TEXT);
            CREATE TABLE rules(id TEXT PRIMARY KEY, record_json TEXT);
            CREATE TABLE interactions(id TEXT PRIMARY KEY, medicine_a TEXT, medicine_b TEXT, status TEXT, reason TEXT, source_id TEXT REFERENCES sources(id));
            CREATE TABLE triples(subject TEXT, predicate TEXT, object TEXT, source_id TEXT REFERENCES sources(id));
            CREATE TABLE metadata(key TEXT PRIMARY KEY, value_json TEXT);
        """)
        conn.executemany("INSERT INTO sources VALUES(:id,:title,:url,:accessed_on)", sources.values())
        conn.executemany("INSERT INTO medicines VALUES(?,?,?,?,?,?,?)", [(m["id"], m["name_en"], m["class_id"], m["route"], m["requires_clinician_authorization"], m["demo_cost_units"], m["demo_burden_units"]) for m in medicines])
        conn.executemany("INSERT INTO medicine_details VALUES(?,?)", [(m["id"], json.dumps(m, ensure_ascii=False)) for m in medicines])
        conn.executemany("INSERT INTO symptoms VALUES(:id,:label_en)", symptoms)
        conn.executemany("INSERT INTO conditions VALUES(:id,:name_en,:note)", conditions)
        conn.executemany("INSERT INTO allergies VALUES(?,?)", [(a["id"], json.dumps(a, ensure_ascii=False)) for a in allergies])
        production_rules = json.loads((DATA / "rules.json").read_text(encoding="utf-8"))
        conn.executemany("INSERT INTO rules VALUES(?,?)", [(f["id"], json.dumps(f, ensure_ascii=False)) for f in flags + emergency + production_rules])
        conn.executemany("INSERT INTO interactions VALUES(?,?,?,?,?,?)", [(i["id"], i["medicine_a"], i["medicine_b"], i["status"], i["reason"], i["source_ids"][0]) for i in interactions])
        triples = []
        for m in medicines:
            src = m["source_ids"][0]
            triples.append((m["id"], "is_a", m["class_id"], src))
            triples.extend((m["id"], "contains", ingredient, src) for ingredient in m["active_ingredients"])
            triples.extend((m["id"], "covers_goal", goal, src) for goal in m["covers_goals"])
        for c in conditions:
            triples.extend((c["id"], "associated_with_symptom", s, c["source_ids"][0]) for s in c["associated_symptoms"])
        for f in flags:
            triples.append((f["medicine_id"], f["status"] + "_with_condition", f["condition_id"], f["source_ids"][0]))
        conn.executemany("INSERT INTO triples VALUES(?,?,?,?)", triples)
        conn.executemany("INSERT INTO metadata VALUES(?,?)", [(k, json.dumps(v, ensure_ascii=False)) for k, v in kb["metadata"].items()])
    temporary.replace(dbpath)
    print(f"Built {len(medicines)} medicines, {len(conditions)} conditions, {len(symptoms)} symptoms, {len(flags)} condition flags, {len(interactions)} pair records, {len(sources)} sources.")


if __name__ == "__main__":
    build()
