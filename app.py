"""MedLogic - Streamlit interface (Person 2).

Run:  streamlit run app.py
"""

import json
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
    choice = st.selectbox("Load an example", list(EXAMPLES), key="example")
    if st.button("Load example", use_container_width=True):
        load_example(choice)
        st.rerun()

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
st.caption("Symbolic AI: knowledge base + forward-chaining rules + Uniform-Cost Search. "
           "**Educational simulation, not for real medical use.**")

if not patient["symptoms"]:
    st.info("Select at least one symptom in the sidebar, or load an example patient.")
    st.stop()

result = find_treatment(patient, weight=weight, kb=kb)
screening = result["screening"]

# Step 1: triage
st.subheader("1. Triage")
if screening["status"] == "emergency":
    st.error("🚨 " + screening.get("message", "Emergency."))
    for f in screening["patient_findings"]:
        st.write(f"- **{f['rule_id']}**: {f['reason']}")
    st.stop()
if screening["status"] == "needs_review":
    st.warning("⚠️ Automatic selection is paused: this patient needs review first.")
    for f in screening["patient_findings"]:
        st.write(f"- **{f['rule_id']}**: {f['reason']}")
    st.stop()
st.success("No red flag detected in the model. Screening can continue.")


def render_proof(node, depth=0):
    """Print the chain of facts and rules that led to a decision."""
    fact = " ".join(str(x) for x in node["fact"])
    rule = f"  ← rule **{node['rule_id']}**" if node.get("rule_id") else "  (input / knowledge fact)"
    st.markdown(f"{'&nbsp;' * 6 * depth}`{fact}`{rule}")
    for premise in node.get("premises", []):
        render_proof(premise, depth + 1)


# Step 2: rules
st.subheader("2. Safety rules (forward chaining)")
a, r, v = st.columns(3)
a.metric("✅ Allowed", len(screening["allowed"]))
r.metric("❌ Removed", len(screening["removed"]))
v.metric("🔍 Needs review", len(screening["needs_review"]))
tab_r, tab_v, tab_a = st.tabs(["Removed", "Needs review", "Allowed"])
with tab_r:
    if not screening["removed"]:
        st.write("No medicine removed.")
    for m in screening["removed"]:
        with st.expander(f"❌ {m['name_en']}"):
            for reason in m["reasons"]:
                st.markdown(f"**{reason['rule_id']}**: {reason['reason']}")
                if reason.get("proof"):
                    st.caption("Proof chain:")
                    render_proof(reason["proof"])
with tab_v:
    for m in screening["needs_review"]:
        reasons = "; ".join(f"{x['rule_id']}: {x['reason']}" for x in m["reasons"])
        st.markdown(f"- **{m['name_en']}**: {reasons}")
with tab_a:
    st.write(", ".join(m["name_en"] for m in screening["allowed"]) or "None")

# Step 3: search
st.subheader("3. Best treatment (Uniform-Cost Search)")
if result["uncovered_goals"]:
    st.warning("No allowed medicine in the model treats: "
               + ", ".join(GOAL_LABEL(g) for g in result["uncovered_goals"])
               + ". Please consult a doctor for this symptom.")
non_goals = [s for s in patient["symptoms"] if s not in kb["goals"]]
if non_goals:
    st.caption("Not a treatment target in this model: " + ", ".join(GOAL_LABEL(s) for s in non_goals))

if result["status"] == "found_within_model":
    st.success("**Proposed treatment: " + " + ".join(NAME(d) for d in result["plan"])
               + f"**  (total cost: {result['cost']:g} teaching units, "
               f"{result['expanded']} states expanded)")
    st.table([{"Medicine": NAME(d),
               "Treats": ", ".join(GOAL_LABEL(g) for g in result["covers"][d]),
               "Price units": MED_BY_ID[d]["demo_cost_units"],
               "Side-effect units": MED_BY_ID[d]["demo_burden_units"],
               "Step cost": step_cost(MED_BY_ID[d], weight)} for d in result["plan"]])
else:
    st.error("No safe combination found in the model. Consult a doctor or pharmacist.")

if result.get("trace"):
    with st.expander("How UCS searched (states in the order they left the queue)"):
        st.table([{"Step": t["step"],
                   "State": " + ".join(NAME(d) for d in t["state"]) or "∅ (empty)",
                   "Total cost": t["cost"],
                   "Goals covered": ", ".join(GOAL_LABEL(g) for g in t["covered"]) or "-"}
                  for t in result["trace"]])
if result.get("rejected_combinations"):
    with st.expander("Combinations rejected by the rules during the search"):
        for c in result["rejected_combinations"]:
            st.markdown(f"- {' + '.join(NAME(d) for d in c['combination'])}: "
                        f"{c['status']}: {'; '.join(c['reasons'])}")

st.divider()
st.caption(screening["notice"] + " " + screening["coverage_notice"]
           + " Costs are invented teaching units, not prices or clinical risk.")
