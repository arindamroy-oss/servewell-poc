"""Explicit offline test double. Its outputs are not model quality evidence."""
import re

from google.genai.errors import ClientError

from .citations import labeled_evidence

from .printer_policy import WIDTH, audience_restricted, unsafe
from .prompts import SlaDueTimes


class FakeBackend:
    def __init__(self, mode: str, *, stated_impact_quote=""):
        self.mode = mode
        self.stated_impact_quote = stated_impact_quote

    def generate(self, stage: str, evidence: dict, schema) -> dict:
        evidence = labeled_evidence(evidence)
        if self.mode == "quota":
            raise ClientError(429, {"error": {"code": 429, "details": [{
                "@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{
                    "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
                    "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}})
        if self.mode == "timeout" or (self.mode == "call2_fail" and stage == "resolution"):
            raise TimeoutError("fake timeout")
        ticket = evidence["ticket"]
        text = ticket["subject"] + " " + ticket["description"]
        printer = bool(re.search(r"printer|receipt|paper jam", text, re.I))
        non_it = bool(re.search(r"salary|payroll|vacation|human resources", text, re.I))
        it = bool(re.search(r"printer|receipt|POS|network|wifi|Wi-Fi|terminal|VPN|portal", text, re.I))
        if stage == "triage":
            notes = " ".join(h["note"] for h in ticket.get("ticket_history", []))
            route = "non_it" if non_it and not it else "l2_escalation" if re.search(r"escalat|E010", text + notes, re.I) else "l1_guided"
            return {"stated_impact_quote": self.stated_impact_quote, "symptoms": [text[:200]], "error_codes": re.findall(r"\bE\d{3,}\b", text),
                    "inferred_category": "Printers" if printer else (ticket["category"] if ticket["category"] in
                        {"POS", "Printers", "Wi-Fi / Network", "Online Orders", "Soft Serve", "Kiosks"} else "General"),
                    "printer_issue": printer, "model_route": route, "confidence": .8,
                    "rationale": "OFFLINE FAKE test double; not a measured model prediction",
                    "non_it_content": "Payroll or HR request: contact the relevant team" if non_it else "",
                    "pure_non_it": non_it and not it, "steps_already_tried": [], "escalation_criteria": []}
        if evidence["triage"]["model_route"] == "l2_escalation":
            criteria = [c for c in evidence["context"] if "when to escalate" in c["heading"].lower()]
            criterion = {"text": criteria[0]["body"].splitlines()[0].lstrip("# "),
                         "citations": [criteria[0]["label"]]} if criteria else None
            return {"requester_summary": "Draft specialist handoff; human approval required", "escalation": {
                "executive_summary": ticket["subject"] or ticket["description"][:160],
                "asset_id": ticket.get("asset_id") or "unknown",
                "error_codes": evidence["triage"]["error_codes"] or "unknown", "steps_already_tried": "unknown",
                "store_impact": "unknown", "priority": ticket["priority"],
                "sla_due_times": SlaDueTimes.from_lookup(evidence["sla"]).model_dump(),
                "escalation_criteria": [criterion] if criterion else "unknown", "recommended_next_steps": []}}
        steps = []
        for chunk in evidence["context"]:
            if not chunk["doc_id"].startswith("runbooks/"):
                continue
            for raw in chunk["body"].splitlines():
                line = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", raw).replace("**", "").strip()
                if not re.match(r"(?:Check|Verify|Confirm|Wait|Ensure|Gently)\b", line) or len(line) < 20:
                    continue
                if len(line) > 220 or WIDTH.search(line) or audience_restricted(line) or unsafe(line, text):
                    continue
                if line not in [s["text"] for s in steps]:
                    steps.append({"text": line, "citations": [chunk["label"]]})
                if len(steps) == 2:
                    return {"requester_summary": "Draft printer checks for human approval", "steps": steps,
                            "work_note": "OFFLINE FAKE output. Verify with the store before applying."}
        return {"requester_summary": "No supported fake guidance; human review needed", "steps": steps}
