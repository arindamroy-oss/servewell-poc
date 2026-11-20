"""Read the demo's named, local evidence and persist owner edge judgments."""

import json
from datetime import datetime, timezone

from servewell.config import DATASET, ROOT
from servewell.storage import atomic_json
from tools.demo_ui.runtime_adapter import TICKET_ID, RequestError

TEST = "frozen-v8-vertex"
EDGE = "frozen-v8-vertex-edge"
DEV = ("dev-fresh-p1", "dev-snap-p1", "dev-snap-p2", "dev-snap-p3", "dev-snap-vxlite-p1",
       "dev-snap-vx36low-p1", "dev-snap-vx36med-p1", "dev-snap-v6-31lite", "dev-fresh-v6-31lite",
       "dev-snap-v6-35lite", "dev-fresh-v6-35lite")
SMOKE = {"demo1": "Unsupported escalation", "demo2": "Undocumented system", "demo4": "Printer offline", "demo5": "Paper jam"}
USABILITY = (
    ("v5", "1/10", "", "R08 · owner accepted", "docs/reviews/owner-review-scorecard-independent.md"),
    ("v6", "5/10", "", "R10 · independent", "docs/reviews/owner-review-scorecard-v6-independent.md"),
    ("v7", "9/10", "27/29", "R12 · independent", "docs/reviews/owner-review-scorecard-v7-independent.md"),
    ("v8", "10/10", "25/26", "R13 · independent", "docs/reviews/owner-review-scorecard-v8-independent.md"),
)


class Evidence:
    def __init__(self, root=ROOT, dataset=DATASET, state_parent=None):
        self.root, self.dataset = root, dataset
        self.smoke = root / "outputs/smoke"
        self.judgments = (state_parent or root / "outputs").absolute() / "ui-practice/edge-judgments"

    @staticmethod
    def _read(path):
        try:
            value = json.loads(path.read_bytes())
            if isinstance(value, dict):
                return value
        except (OSError, ValueError):
            pass
        raise RequestError(f"Saved evidence is missing or unreadable ({path.name}).", 404)

    def _report(self, filename):
        report = self._read(self.smoke / filename)
        return report.get("reports", [report])

    def _source(self, run_id):
        folder = self.root / "outputs/eval" / run_id
        status = self._read(folder / "status.json")
        manifest = self._read(folder / "manifest.json")
        manifest_name = TEST if run_id == EDGE else run_id
        if (status.get("status") != "complete" or status.get("backend") != "real"
                or status.get("run_id") != run_id or manifest.get("name") != manifest_name):
            raise RequestError("This source is not a completed real-model run.", 404)
        return folder, manifest

    def saved(self, ticket_id, task, source=""):
        if source in SMOKE:
            result = self._read(self.smoke / f"demo-smoke-v8/{source}.json")
            if (result.get("backend") != "real" or result.get("task") != task
                    or ticket_id not in ("", result.get("ticket_id")) or not result.get("run_id")):
                raise RequestError("No matching real v8 smoke output for this ticket and task.", 404)
            return {"result": result, "recorded_run_id": result["run_id"], "model": "gemini-3.1-flash-lite",
                    "source": f"outputs/smoke/demo-smoke-v8/{source}.json"}
        if not TICKET_ID.fullmatch(ticket_id) or task not in ("fresh", "snapshot"):
            raise RequestError("Choose a saved scenario or enter a dataset ticket ID such as INC-00248.")
        if source and source not in (TEST, EDGE, *DEV):
            raise RequestError("Unknown saved evidence source.")
        for run_id in ((source,) if source else (TEST, EDGE, *DEV)):
            path = self.root / "outputs/eval" / run_id / "tickets" / f"{task}-{ticket_id}.json"
            if not path.is_file():
                continue
            _, manifest = self._source(run_id)
            wrapper = self._read(path)
            result = wrapper.get("result") or {}
            if (wrapper.get("backend") != "real" or result.get("backend") != "real"
                    or wrapper.get("ticket_id") != ticket_id or result.get("ticket_id") != ticket_id
                    or wrapper.get("task") != task or result.get("task") != task
                    or result.get("run_id") != run_id or result.get("manifest_hash") != manifest.get("hash")):
                raise RequestError("The saved result does not match its ticket, task and run provenance.", 404)
            return {"result": result, "recorded_run_id": run_id, "model": manifest["spec"]["model"],
                    "source": path.relative_to(self.root).as_posix()}
        raise RequestError("No saved output for this ticket and task. Choose Practice or Live with this input.", 404)

    def _expectations(self):
        expected = self._read(self.root / "eval/edge_expectations.json")["cases"]
        return {row["ticket_id"]: row for row in expected}

    def edge_table(self):
        expectation = self._expectations()
        report = next(r for r in self._report("frozen-v8-vertex-report.json") if r["run_id"] == EDGE)["edge"]
        checks = {r["ticket_id"]: r for r in report["records"]}
        rows = []
        for ticket_id, expected in expectation.items():
            error = ""
            try:
                row = self.saved(ticket_id, "fresh", EDGE)["result"]["outcome"]
            except RequestError as exc:
                row, error = None, str(exc)
            review_path = self.judgments / f"{ticket_id}.json"
            judgment = self._read(review_path) if review_path.is_file() else None
            rows.append({"ticket_id": ticket_id, "expectation": expected, "outcome": row,
                         "automated": checks.get(ticket_id), "judgment": judgment,
                         "error": error or ("No matching automated checks." if ticket_id not in checks else "")})
        return {"automated": report["automated_check_pass_rate"], "rows": rows}

    def edge_result(self, ticket_id):
        if ticket_id not in self._expectations():
            raise RequestError("Unknown edge ticket.", 404)
        return self.saved(ticket_id, "fresh", EDGE)

    def judge(self, body):
        ticket_id, judgment, note = (body.get(field) for field in ("ticket_id", "judgment", "note"))
        if (set(body) != {"ticket_id", "judgment", "note"} or not isinstance(ticket_id, str)
                or ticket_id not in self._expectations() or judgment not in ("agree", "concern")
                or not isinstance(note, str) or len(note) > 2000):
            raise RequestError("Choose Agree or Concern for an edge ticket and enter at most 2,000 characters.")
        record = {"ticket_id": ticket_id, "judgment": judgment, "note": note.strip(),
                  "updated_at": datetime.now(timezone.utc).isoformat()}
        path = self.judgments / f"{ticket_id}.json"
        if path.resolve() != path:
            raise RequestError("The UI judgment path redirects outside its designated directory.", 500)
        atomic_json(path, record)
        return record

    def results(self):
        def rows(report):
            return [{"task": task, "accuracy": value["overall"]["accuracy"], "baselines": value["baselines"],
                     "unsafe_l1": value["overall"]["safety"]["unsafe_l1"], "delivery": value["overall"]["delivery"],
                     "delivered_escalation": value["overall"]["safety"]["delivered_escalation"]}
                    for task, value in report["routing"].items()]

        candidates, trial, errors = [], [], []
        for version in (5, 6, 7, 8):
            run_id = f"frozen-v{version}-vertex"
            filename = f"{run_id}-report.json"
            try:
                report = next(r for r in self._report(filename) if r["run_id"] == run_id)
                candidates.append({"label": f"v{version}", "source": filename, "rows": rows(report)})
            except (RequestError, StopIteration, KeyError, TypeError):
                errors.append(f"Missing or incomplete evidence: {filename}.")
        for model in ("31lite", "35lite"):
            filename = f"dev-v6-{model}-report.json"
            try:
                for report in self._report(filename):
                    trial.append({"label": "3.1 Flash-Lite" if model == "31lite" else "3.5 Flash-Lite",
                                  "source": filename, "rows": rows(report)})
            except (RequestError, KeyError, TypeError):
                errors.append(f"Missing or incomplete evidence: {filename}.")
        return {"candidates": candidates, "trial": trial, "usability": USABILITY, "errors": errors,
                "comparison_source": "outputs/smoke/v8-results-comparison.md"}
