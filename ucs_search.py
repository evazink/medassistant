"""Person 2 - Search part: Uniform-Cost Search over sets of medicines.

Pipeline:  patient -> screen_patient() (Person 1, rules) -> allowed medicines
           -> find_treatment() (this file, UCS) -> cheapest safe combination

Search problem
- State:        a set of newly selected medicines (stored as a sorted tuple)
- Initial state: the empty set ()
- Action:       add one allowed medicine that covers at least one goal not yet covered
- Validity:     every new state is checked with validate_combination() (Person 1),
                because two medicines that are each allowed can still clash together
- Step cost:    demo_cost_units + weight * demo_burden_units  (invented teaching units)
- Goal test:    every coverable goal is covered

UCS always expands the state with the lowest total cost first (priority queue, heapq).
With positive step costs, the first goal state taken out of the queue is optimal.

bfs_treatment() solves the same problem with Breadth-First Search. It finds the plan
with the FEWEST medicines, not the cheapest one. It is only used to compare results.
"""

import heapq
import math
from collections import deque

from rules_engine import load_database, screen_patient, validate_combination


def goals_from_symptoms(symptoms, kb):
    """The symptoms the patient selected that a medicine in the model can target."""
    goals = set(kb["goals"])
    return [s for s in symptoms if s in goals]


def step_cost(medicine, weight):
    return medicine["demo_cost_units"] + weight * medicine["demo_burden_units"]


def _prepare(patient, goals, kb):
    """Run the rules, then split the goals into coverable and uncoverable ones."""
    screening = screen_patient(patient, kb)
    if not screening["search_permitted"]:
        return screening, None, None, None
    candidates = {m["id"]: m for m in screening["allowed"]}
    coverable = {g for m in candidates.values() for g in m["covers_goals"]}
    target = set(goals) & coverable
    uncovered = sorted(set(goals) - coverable)
    return screening, candidates, target, uncovered


def _result(status, screening, goals, uncovered, **extra):
    return {"status": status, "goals": list(goals), "uncovered_goals": uncovered or [],
            "screening": screening, **extra}


def find_treatment(patient, goals=None, weight=1, max_expansions=10000, kb=None):
    """UCS: the cheapest valid combination of allowed medicines covering the goals."""
    if not isinstance(weight, (int, float)) or isinstance(weight, bool) \
            or not math.isfinite(weight) or weight < 0:
        raise ValueError("weight must be a nonnegative number.")
    kb = kb or load_database()
    if goals is None:
        goals = goals_from_symptoms(patient.get("symptoms", []), kb)
    unknown = set(goals) - set(kb["goals"])
    if unknown:
        raise ValueError("Unknown goals: " + ", ".join(sorted(unknown)))

    screening, candidates, target, uncovered = _prepare(patient, goals, kb)
    if candidates is None:
        return _result(screening["status"], screening, goals, None,
                       plan=None, reasons=screening["patient_findings"])
    if not target:
        return _result("no_solution_within_model", screening, goals, uncovered,
                       plan=None, expanded=0, trace=[])

    frontier = [(0, ())]               # priority queue of (total cost, state)
    best_cost = {(): 0}                # cheapest known cost of each state
    expanded, trace, rejected = 0, [], []
    while frontier:
        if expanded >= max_expansions:
            return _result("limit_reached", screening, goals, uncovered,
                           plan=None, expanded=expanded, trace=trace)
        cost, state = heapq.heappop(frontier)
        if cost != best_cost[state]:   # an outdated, more expensive copy: skip it
            continue
        expanded += 1
        covered = {g for d in state for g in candidates[d]["covers_goals"]} & target
        trace.append({"step": expanded, "state": list(state), "cost": cost,
                      "covered": sorted(covered)})
        if target <= covered:          # goal test
            return _result("found_within_model", screening, goals, uncovered,
                           plan=list(state), cost=cost, expanded=expanded,
                           trace=trace, rejected_combinations=rejected,
                           covers={d: sorted(set(candidates[d]["covers_goals"]) & target)
                                   for d in state})
        for drug, medicine in candidates.items():
            if drug in state or not set(medicine["covers_goals"]) & (target - covered):
                continue
            successor = tuple(sorted((*state, drug)))
            verdict = validate_combination(patient, list(successor), kb)
            if verdict["status"] != "eligible_within_model":
                rejected.append({"combination": list(successor), "status": verdict["status"],
                                 "reasons": [r.get("reason", "") for r in verdict["reasons"]]})
                continue
            new_cost = cost + step_cost(medicine, weight)
            if new_cost < best_cost.get(successor, math.inf):
                best_cost[successor] = new_cost
                heapq.heappush(frontier, (new_cost, successor))
    return _result("no_solution_within_model", screening, goals, uncovered,
                   plan=None, expanded=expanded, trace=trace, rejected_combinations=rejected)


def bfs_treatment(patient, goals=None, weight=1, kb=None):
    """BFS on the same problem, for comparison: fewest medicines, cost ignored."""
    kb = kb or load_database()
    if goals is None:
        goals = goals_from_symptoms(patient.get("symptoms", []), kb)
    screening, candidates, target, uncovered = _prepare(patient, goals, kb)
    if candidates is None or not target:
        return {"status": "no_search", "plan": None, "expanded": 0}
    queue, seen, expanded = deque([()]), {()}, 0
    while queue:
        state = queue.popleft()
        expanded += 1
        covered = {g for d in state for g in candidates[d]["covers_goals"]} & target
        if target <= covered:
            cost = sum(step_cost(candidates[d], weight) for d in state)
            return {"status": "found_within_model", "plan": list(state),
                    "cost": cost, "expanded": expanded}
        for drug, medicine in candidates.items():
            if drug in state or not set(medicine["covers_goals"]) & (target - covered):
                continue
            successor = tuple(sorted((*state, drug)))
            if successor in seen:
                continue
            seen.add(successor)
            if validate_combination(patient, list(successor), kb)["status"] == "eligible_within_model":
                queue.append(successor)
    return {"status": "no_solution_within_model", "plan": None, "expanded": expanded}


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "examples/allergy_and_fever.json"
    patient = json.loads(path.read_text(encoding="utf-8"))
    result = find_treatment(patient)
    result.pop("screening")
    print(json.dumps(result, indent=2))
