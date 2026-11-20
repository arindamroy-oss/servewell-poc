"""Small CLI dispatch; offline commands never resolve model credentials."""
import argparse
import json
import sys
from pathlib import Path

from .evaluation.split import write_split
from .spend import SpendCapReached, SpendUnavailable


def main() -> None:
    parser = argparse.ArgumentParser(prog="servewell")
    commands = parser.add_subparsers(dest="command", required=True)
    evaluation = commands.add_parser("eval").add_subparsers(dest="evaluation", required=True)
    evaluation.add_parser("split")
    from .evaluation.cli import add_commands as add_evaluation
    from .runtime_cli import add_commands as add_runtime
    add_evaluation(evaluation)
    add_runtime(commands)
    for name in ("baselines", "retrieval"):
        command = evaluation.add_parser(name)
        command.add_argument("--split", choices=("dev", "test"), default="test" if name == "baselines" else "dev")
        command.add_argument("--output", type=Path)
        if name == "retrieval":
            command.add_argument("--task", choices=("snapshot", "fresh"), default="snapshot")
    commands.add_parser("budget")
    spend = commands.add_parser("spend").add_subparsers(dest="spend_action")
    estimate = spend.add_parser("estimate")
    estimate.add_argument("--run-kind", choices=("dev-snapshot", "dev-fresh", "frozen", "edge"), required=True)
    estimate.add_argument("--model", required=True)
    estimate.add_argument("--thinking", type=int, required=True)
    estimate.add_argument("--from-run", action="append", required=True)
    probe = commands.add_parser("probe-model")
    probe.add_argument("--model", action="append", help="model ID to probe; repeatable")
    args = parser.parse_args()
    try:
        if args.command == "eval" and args.evaluation == "split":
            result = write_split()
            print(json.dumps({key: len(result[key]) for key in ("dev", "test", "edge")}))
        elif args.command == "eval" and args.evaluation not in {"baselines", "retrieval"}:
            from .evaluation.cli import dispatch
            result = dispatch(args)
            print(json.dumps(result, indent=2))
            if result.get("exit_code"):
                raise SystemExit(result["exit_code"])
        elif args.command == "eval":
            if args.evaluation == "baselines":
                from .evaluation.baselines import evaluate_baselines
                result = evaluate_baselines(args.split)
            else:
                from .evaluation.retrieval_eval import evaluate_retrieval
                result = evaluate_retrieval(args.split, args.task)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                with args.output.open("x", encoding="utf-8") as stream:
                    json.dump(result, stream, indent=2); stream.write("\n")
            print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))
        elif args.command == "budget":
            from .evaluation.budget import render_budget
            print(render_budget())
        elif args.command == "spend":
            from .config import Settings
            from .manifest import readiness
            from .spend import SpendLedger
            settings = Settings()
            if not (settings.root / "eval/readiness.json").is_file():
                raise SpendUnavailable("Spend unavailable: recorded readiness is missing")
            if args.spend_action == "estimate":
                from .evaluation.spend_estimate import estimate
                result = estimate(settings, run_kind=args.run_kind, model=args.model,
                                  thinking=args.thinking, from_runs=args.from_run)
            else: result = SpendLedger(settings.root, readiness(settings.root)).report()
            print(json.dumps(result, indent=2))
        elif args.command == "probe-model":
            from .probe import probe_models
            print(json.dumps(probe_models(models=args.model) if args.model else probe_models(), indent=2))
        else:
            from .runtime_cli import dispatch
            result = dispatch(args)
            print(json.dumps(result, indent=2))
            if result.get("exit_code"):
                raise SystemExit(result["exit_code"])
    except SpendUnavailable as error:
        if args.command != "spend":
            print(f"Error: {error}", file=sys.stderr)
            raise SystemExit(2) from None
        print(json.dumps({"status": "unavailable", "reason": str(error)}))
    except SpendCapReached:
        print(json.dumps({"stop_reason": "spend_cap_reached", "exit_code": 5}))
        raise SystemExit(5) from None
    except (ValueError, FileExistsError, OSError) as error:
        message = f"model probe failed ({type(error).__name__}); details redacted" if args.command == "probe-model" else str(error)
        print(f"Error: {message}", file=sys.stderr)
        raise SystemExit(2) from None
    except Exception as error:
        if args.command != "probe-model":
            raise
        print(f"Error: model probe failed ({type(error).__name__}); details redacted", file=sys.stderr)
        raise SystemExit(2) from None
