# Medical assistant powered by symbolic AI

## Team

| Member | Part | Contributions |
|---|---|---|
| Eva Zinkovskaia ([@evazink](https://github.com/evazink)) | Part 1 | Knowledge base (`data/`), rule engine with forward chaining (`rules_engine.py`, `data/rules.json`), data generation scripts, example patients, `tests/test_part1.py`, `ucs_reference.py` |
| Wissal Ramdani ([@wissal3001](https://github.com/wissal3001)) | Part 2 | `ucs_search.py`, `app.py`, `tests/test_part2.py`, integration and GitHub repository |

This prototype is an assistant that helps patient to pick medicine treatment for the disease based on his/her symptoms and allergies. Real generic names are paired with selected source-linked facts. Clinical validation, doses, treatment duration, complete product ingredients, and exhaustive clinical interaction assessment are outside this prototype. A clinical professional must review any real prescription. An `allowed` entry means `eligible_within_model`.

MedLogic combines a semantic-network knowledge representation with Horn-style production rules and forward chaining. The interface uses Uniform-Cost Search to find a valid combination that covers the required goals at the lowest simulated cost. Breadth-First Search is implemented as a baseline that minimizes the number of medicines.

The program reports on proposed additional medicines. A removal from the candidate
list is not an instruction to discontinue an existing prescribed medicine.

## Contents

- `data/knowledge_base.json` is the authoritative, readable dataset.
- `data/medlogic.sqlite` contains relational tables and a semantic-network `triples` table.
- `data/medicines_20.csv` opens in Excel with English names and source URLs.
- `data/conditions.csv`, `data/condition_flags.csv`, `data/interactions.csv`, and `data/allergies.csv` are additional readable exports.
- `data/rules.json` holds eight explicit Horn-style production rules.
- `rules_engine.py` evaluates the rules to a fixed point and returns first-proof explanations.
- `ucs_reference.py` is an optional, functioning integration reference.
- `examples/` contains input JSON patients, expected summaries and one complete response.
- `tests/test_part1.py` checks decision boundaries, data integrity and UCS optimality on a small case.
- `SOURCES.md` lists the consulted medicine/condition sources and available external databases.

## Run

Use Python 3.10 or later. All runtime modules are from the standard library.
Open a terminal in this directory.

```bash
python rules_engine.py examples/penicillin_allergy.json --output result.json
python ucs_reference.py
python -m unittest discover -s tests -v
```

The data files are already built. To regenerate their contents after editing the
source facts, run `python build_database.py`, followed by `python export_examples.py`.
Edit `build_database.py` for data changes and `data/rules.json` for production-rule
changes. Regeneration replaces the local generated database/CSV/JSON exports.

## Person 1 input contract

```json
{
  "age": 30,
  "symptoms": ["fever", "sneezing"],
  "allergies": ["penicillin"],
  "conditions": ["allergic_rhinitis"],
  "current_medicines": [],
  "pregnant": false,
  "breastfeeding": false,
  "trying_to_conceive": false,
  "red_flags_reviewed": true,
  "clinician_approved_medicines": []
}
```

Use exact IDs from the JSON catalogs. Inputs are structured selections, not free
text. Empty lists represent explicitly reported absence of an item. A missing or
unknown required field triggers review. Current medicine IDs may also be external
context ingredients such as `warfarin` and `clopidogrel`. Missing interaction
coverage triggers review for the affected candidates. Brand names and combination
products need normalization and ingredient resolution before using this API.

Pregnancy, breastfeeding, trying to conceive and age under 18 trigger a model-scope
review. These are design limits, not statements that every medicine is contraindicated.
The red-flag checklist is limited and must be presented explicitly in the future UI.
Its completion does not rule out every possible medical emergency.

## Person 1 output contract

```python
from rules_engine import screen_patient, validate_combination

screened = screen_patient(patient)
if screened["search_permitted"]:
    candidates = screened["allowed"]
    verdict = validate_combination(patient, ["paracetamol", "cetirizine"])
```

Output fields include `status`, `triage`, `search_permitted`, `allowed`, `removed`,
`needs_review`, `patient_findings`, `trace`, `notice`, and `coverage_notice`.
Each removed/review item has reasons with a rule ID and source references where
medical facts are involved. Policy and input-validation rules are identified as
such. Symbolic deductions include a recursive proof tree back to source facts.

Priority is emergency, then patient-level review, then per-candidate exclusion,
per-candidate review, and eligibility within the model. Emergency and patient-level
review return no allowed candidates. A known exclusion remains visible even when
other facts also require review. Medicines awaiting review never enter automatic
search. An unknown drug pair is never automatically labelled compatible.

## Methods demonstrated

The semantic network contains `contains`, `is_a`, `covers_goal`,
`associated_with_symptom` and condition-flag relations. The rule engine uses
predicate-like facts and variable matching. Positive production rules are applied
repeatedly until no new fact is added. For example, a penicillin-class allergy
derives an amoxicillin-ingredient allergy, which derives a candidate exclusion.
This is forward chaining and a limited Horn-clause form of predicate reasoning.
It is not a general first-order theorem prover or an OWL reasoner.

Condition/symptom associations are descriptive. The engine does not infer a
confirmed diagnosis from them. Amoxicillin is a penicillin-class antibiotic;
`amoxicillin` is its active ingredient in this generic record.

## Person 2 integration

Call `screen_patient` first. Pass only `allowed` items to the search and filter
them by requested goals. On EVERY proposed addition, call `validate_combination`.
Individually eligible medicines can still conflict with each other. Check both
current medicines and newly selected candidates.

Use UCS states that are sets of newly selected medicine IDs. An action adds a
candidate, the goal test checks all requested goals, and the incremental teaching
cost is `demo_cost_units + weight * demo_burden_units`. Costs are nonnegative,
invented units. They are neither current prices nor medical risk estimates.
Hard exclusions and unresolved review findings are outside the searchable set.

The included UCS uses `heapq`, deduplicates states, and distinguishes an exhausted
search with no solution from a search stopped by its expansion limit. It returns
the minimum of this specific teaching objective. A symptom such as cough may
remain uncovered; it must not silently disappear from the goal set. Already-taken
medicines are screening context, and this implementation does not calculate their
ongoing symptom coverage or change their regimen.

The three antibiotics have no general fever/cough/sore-throat coverage. Their
special goal requires a clinician-entered bacterial context and authorization for
each candidate. Authorization is a teaching input, not an automated clinical approval.
The same principle guards asthma, blood-pressure and glucose-control medicines.

## Reproducible examples

- `healthy_adult.json` shows baseline screening.
- `penicillin_allergy.json` shows a multistep allergy proof.
- `ulcer_history.json` shows conservative NSAID exclusion.
- `current_nsaid.json` shows current-regimen conflicts and duplication.
- `emergency.json` suppresses selection before patient-data completion.
- `no_solution.json` has no candidate for fever after exclusions.
- `unknown_pair.json` demonstrates an unresolved combination.
- `allergy_and_fever.json` integrates forward chaining with UCS.
- `kidney_review.json` separates a caution from an absolute exclusion.
- `missing_patient_data.json` demonstrates incomplete input handling.

## Part 2: search + interface

- `ucs_search.py`: Uniform-Cost Search (`find_treatment`) built on Person 1's API.
  Goals = the patient's symptoms that the model can target. Goals that no allowed
  medicine covers are returned in `uncovered_goals` and shown in the UI (never dropped
  silently). Every successor state is checked with `validate_combination`.
  `bfs_treatment` solves the same problem with BFS (fewest medicines) for comparison.
- `app.py`: Streamlit interface. Sidebar = patient input (or load an example patient).
  Page = 1. triage, 2. rules (removed / needs review / allowed, with the proof chain of
  each removal), 3. UCS result (treatment, cost, states expanded, search trace, rejected
  combinations).
- `tests/test_part2.py`: UCS optimality against brute force, emergency/review stop,
  uncovered goals, removed medicines never proposed, bad inputs.

```bash
pip install -r requirements.txt
streamlit run app.py
python ucs_search.py examples/allergy_and_fever.json
python -m unittest discover -s tests -v
```
