"""Optional reference for Person 2; keeps the Person 1 API independently usable."""

import heapq
import math

from rules_engine import load_database, screen_patient, validate_combination


def find_plan(patient, goals, burden_weight=1, max_expansions=10000):
    """Uniform-cost search over SETS of new medicines, with positive step costs.

    Returns an optimum of the finite teaching objective only. Counts repeated
    arrangements once, checks each combination, and never purchases safety by
    paying a penalty. A resource limit is distinct from an exhaustive no-solution.
    """
    if isinstance(burden_weight, bool) or not isinstance(burden_weight, (int, float)):
        raise ValueError("burden_weight must be a nonnegative finite number.")
    if not math.isfinite(burden_weight) or burden_weight < 0:
        raise ValueError("burden_weight must be a nonnegative finite number.")
    if type(max_expansions) is not int or max_expansions < 1:
        raise ValueError("max_expansions must be a positive integer.")
    if not isinstance(goals, list) or any(not isinstance(g, str) for g in goals):
        raise ValueError("goals must be a list of string identifiers.")
    kb = load_database()
    unknown = set(goals) - set(kb["goals"])
    if unknown:
        return {"status": "unknown_goal", "goals": sorted(unknown)}
    screening = screen_patient(patient, kb)
    if not screening["search_permitted"]:
        return {"status": screening["status"], "plan": None,
                "reasons": screening["patient_findings"]}
    candidates = {m["id"]: m for m in screening["allowed"]}
    target = set(goals)
    frontier = [(0, ())]
    best_cost = {(): 0}
    expanded = 0
    log = []
    while frontier:
        if expanded >= max_expansions:
            return {"status": "limit_reached", "plan": None, "expanded": expanded, "trace": log}
        cost, selected = heapq.heappop(frontier)
        if cost != best_cost[selected]:
            continue
        expanded += 1
        covered = {goal for drug in selected for goal in candidates[drug]["covers_goals"]}
        log.append({"state": list(selected), "cost": cost, "covered": sorted(covered)})
        if target <= covered:
            return {"status": "found_within_model", "plan": list(selected),
                    "objective": cost, "expanded": expanded, "trace": log,
                    "notice": "Optimum under invented teaching costs, not clinical optimality."}
        for drug, medicine in candidates.items():
            if drug in selected or not (set(medicine["covers_goals"]) & (target - covered)):
                continue
            successor = tuple(sorted((*selected, drug)))
            verdict = validate_combination(patient, list(successor), kb)
            if verdict["status"] != "eligible_within_model":
                continue
            step_cost = medicine["demo_cost_units"] + burden_weight * medicine["demo_burden_units"]
            if not math.isfinite(step_cost) or step_cost <= 0:
                raise ValueError("Teaching costs must be finite and positive.")
            next_cost = cost + step_cost
            if next_cost < best_cost.get(successor, math.inf):
                best_cost[successor] = next_cost
                heapq.heappush(frontier, (next_cost, successor))
    return {"status": "no_solution_within_model", "plan": None, "expanded": expanded, "trace": log}


if __name__ == "__main__":
    import json
    from pathlib import Path

    patient = json.loads((Path(__file__).parent / "examples/allergy_and_fever.json").read_text())
    print(json.dumps(find_plan(patient, ["fever", "sneezing"]), indent=2))
