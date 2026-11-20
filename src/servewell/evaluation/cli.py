"""Evaluation CLI surface; generation runners are imported only on dispatch."""


def add_commands(evaluation):
    route = evaluation.add_parser("routing")
    route.add_argument("--task", choices=("snapshot", "fresh"), required=True)
    route.add_argument("--split", choices=("dev", "test"), default="dev")
    route.add_argument("--max-calls", type=int, required=True)
    route.add_argument("--run-id")
    frozen = evaluation.add_parser("freeze")
    frozen.add_argument("--name", required=True)
    for name in ("run-frozen", "edge"):
        command = evaluation.add_parser(name)
        command.add_argument("--manifest", required=True)
        command.add_argument("--max-calls", type=int, required=True)
    report = evaluation.add_parser("report")
    report.add_argument("run_ids", nargs="+")
    report.add_argument("--with-retry", action="append")
    retry = evaluation.add_parser("retry-unavailable")
    retry.add_argument("--source", required=True)
    retry.add_argument("--manifest", required=True)
    retry.add_argument("--run-id", required=True)
    retry.add_argument("--max-calls", type=int, required=True)
    retry.add_argument("--prior", action="append", default=[])


def dispatch(args, settings=None):
    from ..config import Settings
    settings = settings or Settings()
    if args.evaluation == "report":
        from .report import recompute, with_availability_retry
        if args.with_retry:
            if len(args.run_ids) != 1:
                raise ValueError("--with-retry requires exactly one source run")
            return {"reports": [with_availability_retry(args.run_ids[0], args.with_retry, settings.root)]}
        return {"reports": [recompute(name, settings.root) for name in args.run_ids]}
    if args.evaluation == "retry-unavailable":
        from .availability import retry_unavailable
        return retry_unavailable(args.source, args.manifest, run_id=args.run_id,
                                 max_calls=args.max_calls, settings=settings, priors=args.prior)
    if args.evaluation == "freeze":
        from ..manifest import freeze
        frozen = freeze(args.name, settings)
        return {"name": frozen["name"], "hash": frozen["hash"], "backend": frozen["spec"]["backend"]}
    from .runner import edge, routing, run_frozen
    if args.evaluation == "routing":
        return routing(task=args.task, split=args.split, max_calls=args.max_calls, run_id=args.run_id, settings=settings)
    function = edge if args.evaluation == "edge" else run_frozen
    return function(args.manifest, max_calls=args.max_calls, settings=settings)
