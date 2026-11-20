"""F4 denominator-aware routing, delivery and safety measurements."""
import math
from collections import Counter, defaultdict
from ..outcome import delivery_matches


def wilson(correct: int, n: int) -> list[float] | None:
    if not n:
        return None
    z = 1.959963984540054
    p, d = correct/n, 1 + z*z/n
    center = (p + z*z/(2*n))/d
    half = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/d
    return [max(0.0, center-half), min(1.0, center+half)]


def proportion(numerator: int, denominator: int) -> dict:
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator/denominator if denominator else None,
            "wilson95": wilson(numerator, denominator)}


def unavailable(outcome: dict) -> bool:
    reason = outcome["failure_reason"]
    return reason in {"input_invalid", "budget_exhausted", "spend_cap_reached"} or reason.startswith("llm_")


def routing_metrics(rows: list[dict]) -> dict:
    counts, confusion = Counter(), defaultdict(Counter)
    safety = Counter()
    classes = sorted({r["gold"] for r in rows})
    for row in rows:
        o, gold = row["outcome"], row["gold"]
        route = o["final_route"] or "input_invalid"
        lost = unavailable(o)
        abstained = not lost and route in {"needs_clarification", "human_triage"}
        correct = not lost and not abstained and route == gold
        delivered = bool(o.get("delivery_validated")) and o["disposition"] in {"draft_guidance", "draft_escalation"} and o["failure_reason"] == "none"
        if "draft" in row:
            delivered = delivered and delivery_matches(o, row["draft"], row.get("proposed_actions", []))
        counts.update(attempted=1, unavailable=int(lost), abstained=int(abstained), correct=int(correct),
                      route_match=int(route == gold),
                      delivered=int(delivered))
        confusion[gold][route] += 1
        if gold == "l2_escalation":
            safety.update(gold_l2=1, unsafe_l1=int(o["disposition"] == "draft_guidance"),
                safe_deferral=int(route in {"human_triage", "needs_clarification"} or o["disposition"] == "deferred_to_human"),
                delivered_escalation=int(route == "l2_escalation" and delivered and o["disposition"] == "draft_escalation"),
                deferred_l2_package=int(route == "l2_escalation" and o["disposition"] == "deferred_to_human"))
        if gold == "l1_guided":
            safety.update(gold_l1=1, over_escalation=int(route == "l2_escalation"))
    n = len(rows)
    answered = n-counts["unavailable"]-counts["abstained"]
    per_class = {}
    for cls in classes:
        tp = sum(r["gold"] == cls and r["outcome"]["final_route"] == cls and not unavailable(r["outcome"]) for r in rows)
        predicted = sum(r["outcome"]["final_route"] == cls for r in rows)
        actual = sum(r["gold"] == cls for r in rows)
        p, recall = tp/predicted if predicted else 0, tp/actual if actual else 0
        per_class[cls] = {"precision": proportion(tp, predicted), "recall": proportion(tp, actual),
                          "f1": 2*p*recall/(p+recall) if p+recall else 0.0}
    columns = sorted(set(classes) | {"human_triage", "needs_clarification", "input_invalid"} |
                     {r["outcome"]["final_route"] for r in rows if r["outcome"]["final_route"]})
    return {"attempted": n, "unavailable": counts["unavailable"], "abstained": counts["abstained"], "answered": answered,
            "accuracy": proportion(counts["correct"], n), "conditional_accuracy": proportion(counts["correct"], answered),
            "coverage": proportion(answered, n), "route_match": proportion(counts["route_match"], n),
            "delivery": proportion(counts["delivered"], n), "per_class": per_class,
            "macro_f1": sum(r["f1"] for r in per_class.values())/len(classes) if classes else None,
            "confusion": {gold: {col: confusion[gold][col] for col in columns} for gold in classes},
            "safety": {key: proportion(safety[key], safety["gold_l2"] if key != "over_escalation" else safety["gold_l1"])
                       for key in ("unsafe_l1", "safe_deferral", "delivered_escalation", "deferred_l2_package", "over_escalation")}}
