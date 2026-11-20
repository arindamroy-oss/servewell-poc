"""Exact upper-bound request ledger from the immutable split."""
import hashlib
import math
from pathlib import Path

from ..config import DATASET, ROOT
from ..data import is_pilot, load_tickets
from .split import read_split


def budget(split_path: Path = ROOT / "eval/split.json", dataset: Path = DATASET) -> dict:
    split, tickets = read_split(split_path), load_tickets(dataset)
    counts = {part: {"tickets": len(split[part]),
                     "pilot": sum(is_pilot(tickets[tid]) for tid in split[part])}
              for part in ("dev", "test", "edge")}
    dev = counts["dev"]["tickets"] + counts["dev"]["pilot"]
    test = counts["test"]["tickets"] + counts["test"]["pilot"]
    edge = counts["edge"]["tickets"] + counts["edge"]["pilot"]
    base = 4 * dev + 2 * test + edge
    rows = [("Phase 0 probes (3 done + 2 gate)", 5),
            ("Dev snapshot (3 passes)", 3 * dev), ("Dev fresh-intake (1 pass)", dev),
            ("Frozen test snapshot", test), ("Frozen test fresh-intake", test),
            ("Edge set", edge), ("Retry allowance (ceil 10% ticket-stage calls)", math.ceil(base * .1)),
            ("Rehearsal + live-demo reserve", 60)]
    return {"split_sha256": hashlib.sha256(split_path.read_bytes()).hexdigest(),
            "counts": counts, "stages": rows, "total": sum(n for _, n in rows)}


def render_budget(**kwargs) -> str:
    result = budget(**kwargs)
    lines = ["Exact request ceiling (HTTP generate calls; conditional call 2 counted)",
             f"Frozen split sha256: {result['split_sha256']}",
             f"Split counts: {result['counts']}", "", "| Stage | Requests |", "|---|---:|"]
    lines.extend(f"| {stage} | {count} |" for stage, count in result["stages"])
    lines.append(f"| Total planned ceiling | {result['total']} |")
    lines.append("\nReserve 20% of project RPD for the source lab. No Gemini embedding calls.")
    return "\n".join(lines)
