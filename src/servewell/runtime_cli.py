"""Runtime/ITSM CLI arguments and dispatch; main CLI keeps offline commands."""
import json
import uuid

from .agent import Runtime
from .config import Settings
from .itsm import ITSM
from .llm import LLM
from .manifest import build_manifest
from .storage import fingerprint


def add_commands(commands):
    run = commands.add_parser("run")
    run.add_argument("file", nargs="?")
    run.add_argument("--text")
    for option in ("store", "asset", "priority", "category", "opened"):
        run.add_argument("--" + option)
    run.add_argument("--task", choices=("snapshot", "fresh"), default="fresh")
    run.add_argument("--max-calls", type=int, default=3)
    run.add_argument("--run-id")
    commands.add_parser("pending")
    for name in ("approve", "reject"):
        command = commands.add_parser(name)
        command.add_argument("action_id")
    command = commands.add_parser("show-ticket")
    command.add_argument("ticket_id")
    command = commands.add_parser("reset-sim")
    command.add_argument("--yes", action="store_true")


def dispatch(args, settings: Settings | None = None) -> dict:
    settings = settings or Settings()
    if args.command != "run":
        sim = ITSM(settings.root)
        if args.command == "pending": return {"actions": sim.pending()}
        if args.command in {"approve", "reject"}: return sim.decide(args.action_id, args.command == "approve")
        if args.command == "show-ticket": return sim.show(args.ticket_id)
        return sim.reset(yes=args.yes)
    if bool(args.file) == (args.text is not None):
        raise ValueError("Provide exactly one JSON file or --text")
    if args.file:
        from pathlib import Path
        payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
        if not isinstance(payload, dict): raise ValueError("Ticket JSON must be an object")
    else:
        payload = {"description": args.text}
    for option, field in (("store", "store_id"), ("asset", "asset_id"), ("priority", "priority"),
                          ("category", "category"), ("opened", "date_opened")):
        if getattr(args, option) is not None: payload[field] = getattr(args, option)
    run_id = args.run_id or "live-" + uuid.uuid4().hex[:12]
    spec = build_manifest(settings)
    manifest = {"name": run_id, "spec": spec, "hash": fingerprint(spec), "exploratory": True}
    from .storage import safe_name
    with LLM(settings.root / "outputs/runs" / safe_name(run_id), manifest,
             root=settings.root, max_calls=args.max_calls) as llm:
        return Runtime(llm, settings=settings, run_id=run_id).run_ticket(payload, task=args.task)
