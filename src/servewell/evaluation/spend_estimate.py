"""Offline stage-token planning scenarios; never imports a model client."""
from collections import defaultdict
from decimal import Decimal
from math import ceil

from ..spend import SpendLedger, cost_usd, prices_for
from ..storage import read_events, safe_name


def estimate(settings, *, run_kind, model, thinking, from_runs):
    from .budget import budget
    from ..manifest import readiness

    if not isinstance(thinking, int) or isinstance(thinking, bool) or thinking < 0:
        raise ValueError("Planning thinking budget must be a nonnegative integer")
    ready = readiness(settings.root)
    prices = prices_for(ready, model)
    samples = defaultdict(list)
    for run_id in dict.fromkeys(from_runs):
        run_id = safe_name(run_id)
        candidates = [settings.root / "outputs" / parent / run_id / "requests.jsonl" for parent in ("eval", "runs")]
        paths = [p for p in candidates if p.is_file()]
        if len(paths) != 1: raise ValueError("--from-run must identify exactly one saved request ledger")
        for event in read_events(paths[0]):
            if event["event"] != "attempt_completed" or event.get("status") != "ok": continue
            usage = event.get("usage", {})
            prompt, visible = usage.get("prompt_token_count"), usage.get("candidates_token_count")
            if all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in (prompt, visible)):
                samples[event["stage"]].append((prompt, visible))
    split = budget(settings.root / "eval/split.json", settings.dataset)["counts"]
    selected = split[{"dev-snapshot": "dev", "dev-fresh": "dev", "frozen": "test", "edge": "edge"}[run_kind]]
    multiplier = 2 if run_kind == "frozen" else 1
    counts = {"triage": multiplier*selected["tickets"], "resolution": multiplier*selected["pilot"]}
    expected, worst = Decimal(0), Decimal(0)
    stage_details, ceilings = {}, {}
    for stage, count in counts.items():
        if count and not samples[stage]: raise ValueError(f"No measured token usage for {stage}")
        data = samples[stage]
        mean_in = sum(p for p, _ in data)/len(data) if data else 0
        mean_visible = sum(v for _, v in data)/len(data) if data else 0
        ceiling = (2048 if stage == "triage" else 4096) + thinking
        # Planning uses observed input peak +20%, not an invented future token guarantee.
        worst_input = ceil(Decimal(max((p for p, _ in data), default=0))*Decimal("1.2"))
        expected += cost_usd(Decimal(str(mean_in)), Decimal(str(mean_visible)) + thinking, prices)*count
        ceilings[stage] = cost_usd(worst_input, ceiling, prices)
        worst += ceilings[stage]*count
        stage_details[stage] = {"measured_samples": len(data), "mean_input_tokens": mean_in,
            "mean_visible_output_tokens": mean_visible, "planning_input_peak_plus20pct": worst_input,
            "max_output_tokens_including_thinking": ceiling}
    # Nonpilot: at most one triage retry. Pilot: one retry in the costlier stage.
    nonpilot = counts["triage"]-counts["resolution"]
    worst += ceilings["triage"]*nonpilot + max(ceilings.values())*counts["resolution"]
    current = SpendLedger(settings.root, ready).report()
    return {"run_kind": run_kind, "model": model, "thinking_budget": thinking, "prices_per_million": prices,
        "from_runs": list(from_runs), "stage_counts": counts, "stage_usage": stage_details,
        "expected_usd": float(expected), "worst_case_usd": float(max(expected, worst)),
        "pricing_source": ready.get("pricing_source", "https://aistudio.google.com/docs/pricing"),
        "pricing_checked_at": ready.get("pricing_checked_at", "2026-11-13"),
        "remaining_usd": current["remaining_usd"], "scenario_fits_remaining_cap": max(expected, worst) <= Decimal(str(current["remaining_usd"])),
        "assumptions": "Expected: measured mean input/visible output plus full requested thinking budget; worst scenario: observed input peak +20%, configured total-output limits, and one retry per ticket. Not a bound on unseen input lengths or a billing quote; each actual paid attempt is separately reserved."}
