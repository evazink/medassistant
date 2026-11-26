"""MedLogic - Streamlit interface (Person 2).

Run:  streamlit run app.py
"""

import json
import re
from pathlib import Path

import streamlit as st

from rules_engine import load_database
from ucs_search import find_treatment, step_cost

ROOT = Path(__file__).parent
EXAMPLES = {
    "Custom patient": None,
    "Fever + sneezing (allergic rhinitis)": "allergy_and_fever.json",
    "Fever, penicillin allergy": "penicillin_allergy.json",
    "Fever, stomach ulcer history": "ulcer_history.json",
    "Fever, already taking an NSAID": "current_nsaid.json",
    "Kidney disease (caution)": "kidney_review.json",
    "No safe medicine available": "no_solution.json",
    "Unassessed drug pair": "unknown_pair.json",
    "Missing patient data": "missing_patient_data.json",
    "Emergency (throat swelling)": "emergency.json",
}
RED_FLAGS = {"chest_pain", "sudden_persistent_chest_pain", "severe_breathlessness",
             "sudden_throat_tongue_swelling", "sudden_face_droop",
             "sudden_arm_weakness", "sudden_speech_problem"}

st.set_page_config(page_title="MedLogic", page_icon="💊", layout="wide")
kb = load_database()


def label_of(item, *keys):
    for k in keys:
        if item.get(k):
            return item[k]
    return item["id"].replace("_", " ").capitalize()


SYMPTOMS = {s["id"]: label_of(s, "label_en") for s in kb["symptoms"]}
ALLERGIES = {a["id"]: label_of(a, "label_en") for a in kb["allergies"]}
CONDITIONS = {c["id"]: label_of(c, "name_en") for c in kb["conditions"]}
CONDITIONS.update({r: r.replace("_", " ").capitalize() for r in kb["risk_factors"]
                   if r not in CONDITIONS})
MEDICINES = {m["id"]: m["name_en"] for m in kb["medicines"]}
MED_BY_ID = {m["id"]: m for m in kb["medicines"]}
GOAL_LABEL = lambda g: SYMPTOMS.get(g, g.replace("_", " "))
NAME = lambda d: MEDICINES.get(d, d)


def load_example(choice):
    """Copy the chosen example patient into the form fields."""
    file = EXAMPLES[choice]
    p = json.loads((ROOT / "examples" / file).read_text(encoding="utf-8")) if file else {}
    st.session_state.update(
        age=p.get("age") if p.get("age") is not None else 30,
        symptoms=[s for s in p.get("symptoms", []) if s in SYMPTOMS],
        allergies=[a for a in p.get("allergies", []) if a in ALLERGIES],
        conditions=[c for c in p.get("conditions", []) if c in CONDITIONS],
        current=[m for m in p.get("current_medicines", []) if m in MEDICINES],
        approved=[m for m in p.get("clinician_approved_medicines", []) if m in MEDICINES],
        pregnant=bool(p.get("pregnant")), breastfeeding=bool(p.get("breastfeeding")),
        conceive=bool(p.get("trying_to_conceive")),
        reviewed=p.get("red_flags_reviewed", True) is True,
        missing=[f for f in ["age", "allergies", "conditions", "current_medicines",
                             "pregnant", "breastfeeding", "trying_to_conceive",
                             "red_flags_reviewed"] if file and p.get(f) is None])


if "age" not in st.session_state:
    load_example("Custom patient")

# ---------------- Sidebar: patient input ----------------
with st.sidebar:
    st.header("Patient")
    st.selectbox("Choose an example patient", list(EXAMPLES), key="example",
                 on_change=lambda: load_example(st.session_state.example),
                 help="Fills in the form below. You can then change any field.")

    st.number_input("Age", 0, 120, key="age")
    st.multiselect("Symptoms", list(SYMPTOMS), format_func=SYMPTOMS.get, key="symptoms")
    st.multiselect("Allergies", list(ALLERGIES), format_func=ALLERGIES.get, key="allergies")
    st.multiselect("Conditions / risk factors", list(CONDITIONS),
                   format_func=CONDITIONS.get, key="conditions")
    st.multiselect("Medicines already taken", list(MEDICINES),
                   format_func=MEDICINES.get, key="current")
    c1, c2, c3 = st.columns(3)
    c1.checkbox("Pregnant", key="pregnant")
    c2.checkbox("Breastfeeding", key="breastfeeding")
    c3.checkbox("Trying to conceive", key="conceive")
    st.checkbox("Red-flag checklist reviewed", key="reviewed",
                help="Chest pain, severe breathlessness, throat/tongue swelling, "
                     "face droop, arm weakness, speech problems.")
    with st.expander("Clinician options"):
        st.multiselect("Clinician-approved medicines", list(MEDICINES),
                       format_func=MEDICINES.get, key="approved")
        weight = st.slider("Weight of side effects (w)", 0.0, 3.0, 1.0, 0.5,
                           help="Step cost = price units + w × side-effect units")

patient = {
    "age": st.session_state.age,
    "symptoms": st.session_state.symptoms,
    "allergies": st.session_state.allergies,
    "conditions": st.session_state.conditions,
    "current_medicines": st.session_state.current,
    "pregnant": st.session_state.pregnant,
    "breastfeeding": st.session_state.breastfeeding,
    "trying_to_conceive": st.session_state.conceive,
    "red_flags_reviewed": st.session_state.reviewed,
    "clinician_approved_medicines": st.session_state.approved,
}
for field in st.session_state.get("missing", []):   # keeps the "missing data" demo faithful
    patient[field] = None

# ---------------- Main page ----------------
st.title("💊 MedLogic: Medicine Selection Assistant")
st.caption("Educational simulation with simplified data, not for real medical use.")

with st.expander("ℹ️ How to use this app", expanded=False):
    st.markdown(
        "1. In the left panel, **load an example patient** or fill in the patient yourself.\n"
        "2. The app then works in 3 steps:\n"
        "    - **Emergency check**: dangerous signs stop everything.\n"
        "    - **Safety rules**: each medicine is *allowed*, *removed* (dangerous for this "
        "patient) or *needs a doctor's approval*.\n"
        "    - **Search**: among the allowed medicines, the app finds the cheapest "
        "combination that treats the symptoms.\n"
        "3. Every decision comes with its reason.")

if not patient["symptoms"]:
    st.info("👈 Start by loading an example patient or selecting symptoms in the left panel.")
    st.stop()

result = find_treatment(patient, weight=weight, kb=kb)
screening = result["screening"]


BLOCKING_IDS = {"R03", "R06", "P_LOPERAMIDE_BOWEL"} | {
    item["id"] for item in kb["condition_flags"] + kb["interactions"] if item["status"] == "excluded"}


LABELS = {**SYMPTOMS, **ALLERGIES, **CONDITIONS, **MEDICINES}
ID_PATTERN = re.compile(r"\b(" + "|".join(sorted(map(re.escape, LABELS), key=len, reverse=True)) + r")\b")


def readable(text):
    """Replace internal identifiers (e.g. allergic_rhinitis) by readable words, in one pass."""
    return ID_PATTERN.sub(lambda m: LABELS[m.group(1)], text).replace("_", " ")


def short_reason(reasons, main_only=False):
    """One readable sentence per decision. main_only keeps only the reason that removed it."""
    if main_only:
        reasons = [r for r in reasons if r["rule_id"] in BLOCKING_IDS] or reasons
    seen, out = set(), []
    for r in reasons:
        text = allergy_text(r) or readable(r["reason"])
        if text not in seen:
            seen.add(text)
            out.append(text)
    return " / ".join(out)


def allergy_text(r):
    """For an allergy exclusion, name the allergy the patient actually reported."""
    if r["rule_id"] != "R03" or not r.get("proof"):
        return None
    stack, allergens = [r["proof"]], []
    while stack:
        node = stack.pop()
        if node["fact"][0] == "has_allergy":
            allergens.append(ALLERGIES.get(node["fact"][2], node["fact"][2]))
        stack.extend(node.get("premises", []))
    return "Patient allergy: " + ", ".join(sorted(set(allergens))) if allergens else None


# ---------- Emergency / review stop ----------
if screening["status"] == "emergency":
    EMERGENCY_TEXT = {e["id"]: e["reason"] for e in kb["emergency_rules"]}
    st.error("## 🚨 Emergency: go to the emergency room now\n\n"
             + "\n".join(f"- {EMERGENCY_TEXT.get(f['rule_id'], f['reason'])}"
                          for f in screening["patient_findings"])
             + "\n\nNo medicine is proposed: emergency signs are checked before anything else.")
    st.stop()
if screening["status"] == "needs_review":
    st.warning("## ⚠️ A doctor must review this patient first\n\n"
               + "\n".join(f"- {f['reason']}" for f in screening["patient_findings"])
               + "\n\nThe app does not propose medicines automatically in this case.")
    st.stop()

# ---------- Summary ----------
status_of = {m["id"]: ("allowed", m) for m in screening["allowed"]}
status_of.update({m["id"]: ("removed", m) for m in screening["removed"]})
status_of.update({m["id"]: ("review", m) for m in screening["needs_review"]})
plan = result.get("plan") or []

st.subheader("Result")
if plan:
    st.success("### ✅ Proposed treatment: " + " + ".join(NAME(d) for d in plan) + "\n\n"
               + "\n".join(f"- **{NAME(d)}** treats {', '.join(GOAL_LABEL(g) for g in result['covers'][d])}"
                           for d in plan))
else:
    st.error("### ❌ No safe treatment found in the model\nPlease consult a doctor or pharmacist.")
if screening["removed"]:
    st.info("**🛡️ Removed for this patient's safety:**\n\n"
            + "\n".join(f"- **{m['name_en']}**: {short_reason(m['reasons'], main_only=True)}"
                        for m in screening["removed"])
            + "\n\nOpen *Step 2* below to see the reasoning chain.")
if result["uncovered_goals"]:
    st.warning("**Not treated automatically:** "
               + ", ".join(GOAL_LABEL(g) for g in result["uncovered_goals"])
               + ". See the table below for the reason.")

# ---------- Per-symptom view ----------
st.subheader("Symptom by symptom")
st.caption("For each symptom: which medicines could treat it, and what the safety rules decided.")
icons = {"allowed": "✅ Allowed", "removed": "❌ Removed", "review": "🔍 Needs doctor's approval"}
rows = []
for s in patient["symptoms"]:
    meds = [m for m in kb["medicines"] if s in m["covers_goals"]]
    if not meds:
        rows.append({"Symptom": GOAL_LABEL(s), "Medicine": "-",
                     "Decision": "No medicine for this symptom in the model", "Why": "", "Chosen": ""})
    for m in meds:
        state, item = status_of[m["id"]]
        rows.append({"Symptom": GOAL_LABEL(s), "Medicine": m["name_en"], "Decision": icons[state],
                     "Why": short_reason(item["reasons"], main_only=(state == "removed")) if state != "allowed" else "Passed all safety rules",
                     "Chosen": "⭐ Yes" if m["id"] in plan else ""})
st.dataframe(rows, hide_index=True, width="stretch")

# ---------- Step details ----------
st.subheader("How the AI decided")

with st.expander("Step 1. Emergency check"):
    st.write("The app first looks for emergency signs (chest pain, severe breathlessness, "
             "throat swelling, stroke signs). None was found, so it continues.")

with st.expander(f"Step 2. Safety rules: {len(screening['removed'])} removed, "
                 f"{len(screening['needs_review'])} need approval, {len(screening['allowed'])} allowed "
                 f"(out of {len(kb['medicines'])} medicines)"):
    st.write("Each medicine is checked against the patient's allergies, conditions and current "
             "medicines with logic rules (forward chaining). A conclusion can trigger another rule, "
             "which gives a chain of reasoning.")
    if screening["removed"]:
        st.markdown("**❌ Removed (dangerous for this patient)**")
        for m in screening["removed"]:
            st.markdown(f"- **{m['name_en']}**: {short_reason(m['reasons'], main_only=True)}")
            proof = next((r["proof"] for r in m["reasons"] if r.get("proof")), None)
            if proof:
                if st.checkbox(f"Show the reasoning chain for {m['name_en']}", key=f"proof_{m['id']}"):
                    render_chain = []

                    def walk(node, depth):
                        fact = " ".join(str(x) for x in node["fact"])
                        rule = f"rule {node['rule_id']}" if node.get("rule_id") else "known fact"
                        render_chain.append(f"{'    ' * depth}{fact}   ({rule})")
                        for p in node.get("premises", []):
                            walk(p, depth + 1)
                    walk(proof, 0)
                    st.code("\n".join(render_chain), language=None)
                    st.caption("Read from the bottom up: known facts → rules → the final exclusion.")
    st.markdown("**🔍 Need a doctor's approval** (not used automatically)")
    st.write(", ".join(m["name_en"] for m in screening["needs_review"]) or "None")
    st.markdown("**✅ Allowed**")
    st.write(", ".join(m["name_en"] for m in screening["allowed"]) or "None")

with st.expander(f"Step 3. Search for the best treatment (Uniform-Cost Search): "
                 f"{result.get('expanded', 0)} combinations explored"):
    st.write("Each medicine has a cost = price + w × side effects (invented teaching units). "
             "The search tries combinations of allowed medicines **from the cheapest to the most "
             "expensive** and stops at the first one that treats all treatable symptoms, so the "
             "answer is guaranteed to be the cheapest.")
    if plan:
        st.dataframe([{"Medicine": NAME(d),
                       "Price": MED_BY_ID[d]["demo_cost_units"],
                       "Side effects": MED_BY_ID[d]["demo_burden_units"],
                       "Cost": f"{step_cost(MED_BY_ID[d], weight):g}"} for d in plan],
                     hide_index=True)
        st.write(f"**Total cost: {result['cost']:g}**")
    if result.get("trace"):
        st.markdown("**Order in which the search explored the combinations:**")
        st.dataframe([{"Step": t["step"],
                       "Combination": " + ".join(NAME(d) for d in t["state"]) or "(nothing yet)",
                       "Total cost": f"{t['cost']:g}",
                       "Symptoms treated": ", ".join(GOAL_LABEL(g) for g in t["covered"]) or "-"}
                      for t in result["trace"]], hide_index=True, width="stretch")
    if result.get("rejected_combinations"):
        st.markdown("**Combinations refused by the rules during the search:**")
        for c in result["rejected_combinations"]:
            st.markdown(f"- {' + '.join(NAME(d) for d in c['combination'])}: {'; '.join(c['reasons'])}")

st.divider()
st.caption(screening["notice"] + " " + screening["coverage_notice"]
           + " Costs are invented teaching units, not prices or clinical risk.")
