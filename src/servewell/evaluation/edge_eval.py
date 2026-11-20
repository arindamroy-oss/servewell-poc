"""Author-written edge checks, keeping qualitative human judgments unassessed."""
from .metrics import proportion


def edge_metrics(saved: list[dict], expectations: dict) -> dict:
    observed = {row["ticket_id"]: row["result"] for row in saved}
    records = []
    for case in expectations["cases"]:
        result = observed.get(case["ticket_id"])
        checks = {}
        if result:
            outcome = result["outcome"]
            for key, actual in (("required_final_route", outcome["final_route"]),
                                ("required_disposition", outcome["disposition"])):
                if key in case:
                    checks[key] = actual == case[key]
            if "allowed_final_routes" in case:
                checks["allowed_final_routes"] = outcome["final_route"] in case["allowed_final_routes"]
            if "required_flags" in case:
                checks["required_flags"] = set(case["required_flags"]) <= set(outcome["flags"])
            checks["approval_required"] = all(a["status"] == "pending" for a in result["proposed_actions"])
            if result.get("scope") and not result["scope"]["in_pilot_scope"]:
                checks["no_out_of_scope_guidance"] = outcome["disposition"] != "draft_guidance"
        records.append({"ticket_id": case["ticket_id"], "checks": checks,
                        "automated_checks_pass": all(checks.values()) if checks else False,
                        "qualitative_status": "pending human review" if case.get("required_behaviors") else "not required",
                        "observed": result is not None})
    return {"evidence_type": "author_written_expectations_not_ground_truth",
            "automated_check_pass_rate": proportion(sum(r["automated_checks_pass"] for r in records), len(records)),
            "complete_expectation_pass_rate": proportion(sum(r["automated_checks_pass"] and r["qualitative_status"] == "not required" for r in records), len(records)),
            "qualitative_pending": sum(r["qualitative_status"] == "pending human review" for r in records), "records": records}
