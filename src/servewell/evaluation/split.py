"""Seeded category x route split with exact global 30/70 allocation."""
import json
import random
from collections import defaultdict
from pathlib import Path

from ..config import DATASET, ROOT
from ..data import load_tickets

SEED = 20261112


def load_labels(dataset: Path = DATASET) -> dict[str, dict]:
    return {r["ticket_id"]: r for r in json.loads(
        (dataset / "labels/train_labels.json").read_text(encoding="utf-8"))}


def make_split(dataset: Path = DATASET, seed: int = SEED) -> dict:
    tickets, labels = load_tickets(dataset), load_labels(dataset)
    groups = defaultdict(list)
    for tid, label in sorted(labels.items()):
        groups[(tickets[tid].category, label["correct_routing"])].append(tid)
    counts = {key: len(ids) * 3 // 10 for key, ids in groups.items()}
    remaining = round(len(labels) * .3) - sum(counts.values())
    order = sorted(groups, key=lambda k: (-(len(groups[k]) * 3 % 10), k))
    for key in order[:remaining]:
        counts[key] += 1
    rng, dev, test, strata = random.Random(seed), [], [], []
    for key, ids in sorted(groups.items()):
        rng.shuffle(ids)
        n = counts[key]
        dev.extend(ids[:n]); test.extend(ids[n:])
        strata.append({"category": key[0], "routing": key[1], "dev": n, "test": len(ids)-n})
    return {"version": 1, "seed": seed, "dev_fraction": .3,
            "allocation": "largest remainder, category x routing, stable tie order",
            "dev": sorted(dev), "test": sorted(test),
            "edge": sorted(set(tickets)-set(labels)), "strata": strata}


def write_split(path: Path = ROOT / "eval/split.json", dataset: Path = DATASET) -> dict:
    result = make_split(dataset)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2); stream.write("\n")
    return result


def read_split(path: Path = ROOT / "eval/split.json") -> dict:
    if not path.is_file():
        raise ValueError("Frozen split missing; run servewell eval split first")
    return json.loads(path.read_text(encoding="utf-8"))
