"""Disclosed trivial routing baselines; analyst-history rule is snapshot-only."""
from ..data import is_pilot, load_tickets
from .split import load_labels, read_split


def score(ids: list[str], tickets: dict, labels: dict, *, history_rule: bool) -> dict:
    correct = 0
    for tid in ids:
        notes = " ".join(h.note for h in tickets[tid].ticket_history).lower()
        predicted = "l2_escalation" if not history_rule or "escalat" in notes else "l1_guided"
        correct += predicted == labels[tid]["correct_routing"]
    return {"correct": correct, "attempted": len(ids),
            "accuracy": correct / len(ids) if ids else None}


def evaluate_baselines(split: str = "test") -> dict:
    if split not in {"dev", "test"}:
        raise ValueError("Baseline split must be dev or test")
    tickets, labels = load_tickets(), load_labels()
    selected = read_split()[split]
    slices = {split: selected, split + "_pilot": [tid for tid in selected if is_pilot(tickets[tid])],
              "all_labeled": sorted(labels),
              "all_labeled_pilot": [tid for tid in labels if is_pilot(tickets[tid])]}
    return {"split": split, "caveat": "History rule reads analyst worklogs: snapshot only. Fresh baseline is majority.",
            "slices": {name: {"majority": score(ids, tickets, labels, history_rule=False),
                              "history_rule": score(ids, tickets, labels, history_rule=True)}
                       for name, ids in slices.items()}}
