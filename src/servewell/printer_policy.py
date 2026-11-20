"""Small source-quoted printer policy, including the fixed paper-width conflict."""
import re
from dataclasses import dataclass

from .kb import Chunk

POLICY_VERSION = "printer-v8"
WIDTH_LINE = "Check the roll width against the label on the printer or its spec sheet before loading; our documentation has conflicting values."
IPA_LINE = "Our documentation conflicts on cleaning alcohol concentration. Do not clean the print head yourself; ask IT to verify the approved cleaning procedure."


@dataclass(frozen=True)
class PolicyEntry:
    kind: str
    doc_id: str
    chunk_id: str
    quote: str


QUOTES = (
    ("unknown_error", "sop/escalation-procedure.md", "Error code not in knowledge base"),
    ("orientation", "runbooks/printer-wrong-output.md", "Ensure thermal receipt paper is loaded correctly (shiny side down, toward the print head)"),
    ("reload", "runbooks/printer-paper-jam.md", "Reload the roll and close the cover."),
    ("head_audience", "faq/printers-faq.md", "Do not attempt to clean the thermal head yourself"),
    ("ipa_conflict", "runbooks/pos-printer-integration.md", "use lint-free cloth with 70% isopropyl alcohol if visibly dirty"),
    ("ipa_conflict", "runbooks/printer-wrong-output.md", "99% isopropyl alcohol"),
    ("restore_reconnect", "runbooks/printer-wrong-output.md", "Plug in the printer and power on"),
    ("history_basis", "sop/escalation-procedure.md", "Follow standard L1 troubleshooting steps relevant to the issue category:"),
    ("escalation", "sop/escalation-procedure.md", "Customer requests escalation"),
    ("restore_wait", "runbooks/pos-printer-integration.md", "Wait 30 seconds"),
    ("jam_stop", "faq/printers-faq.md", "If paper is wrapped around internal components or the jam doesn't clear easily, **do not force it**—stop and contact IT support to prevent damage."),
    ("restore", "runbooks/pos-printer-integration.md", "Press power button again to restart"),
    ("restore", "runbooks/printer-wrong-output.md", "Power on and wait for the startup sequence to complete (LED should be solid green)"),
    ("restore", "runbooks/printer-paper-jam.md", "Power ON and observe the startup sequence."),
    ("restore", "runbooks/printer-offline.md", "Power on the printer"),
    ("prerequisite", "runbooks/printer-paper-jam.md", "Press the power button on the printer to OFF. Wait 10 seconds before proceeding."),
    ("prohibition", "runbooks/printer-paper-jam.md", "Do NOT use metal tools, scissors, or sharp objects near the print head"),
    ("prohibition", "runbooks/printer-paper-jam.md", "Do not pull forcefully."),
    ("prerequisite", "runbooks/printer-wrong-output.md", "Power off the printer and unplug from wall outlet"),
    ("prerequisite", "runbooks/printer-driver-reinstall.md", "Do not skip the clean uninstall step."),
    ("prerequisite", "runbooks/printer-offline.md", "Power off the printer (hold POWER button 3 seconds)"),
    ("prerequisite", "runbooks/pos-printer-integration.md", "Press and hold the power button on the receipt printer for 10 seconds until it fully shuts down"),
    ("prohibition", "system-specs/star-printer.md", "Use provided cleaning cloth; never use water"),
    ("prohibition", "system-specs/star-printer.md", "Do not operate; escalate to L2"),
    ("prohibition", "system-specs/star-printer.md", "Do not attempt repair; escalate to L2"),
    ("audience", "faq/printers-faq.md", "Do not install updates yourself."),
    ("conflict", "runbooks/printer-paper-jam.md", "Receipt printers use **58mm width**"),
    ("conflict", "faq/printers-faq.md", "Use only 80mm thermal receipt paper"),
)
WIDTH = re.compile(r"\b\d+(?:\.\d+)?\s*(?:[x×]\s*\d+(?:\.\d+)?\s*)?(?:mm|inch)\b", re.I)
PAPER = re.compile(r"(?:load|replac|insert|chang|new|fresh).{0,45}(?:paper|roll)|(?:paper|roll).{0,45}(?:load|replac|insert|chang)", re.I)
NEGATION = re.compile(r"\b(?:not|never|don't|avoid|no)\b", re.I)
ACTION_VERBS = r"(?:use|using|insert|touch|pull|skip|operate|attempt|repair|clean|apply|place|unplug|open|power|turn|install|reinstall|flash|cut)"
PROHIBITED_OBJECTS = r"(?:metal tools?|scissors|sharp (?:objects?|tools?)|water)"


def normalize_units(text: str) -> str:
    """Use one number/unit spelling for policy and factual-specific checks."""
    def normalized(match):
        unit = match[2].casefold()
        if unit.startswith("millimet"): unit = "mm"
        elif unit in {"in", "inches", '"', "″"}: unit = "inch"
        return match[1] + " " + unit
    return re.sub(r"(\d)[\s\-\u2010-\u2015\u2212]*(millimet(?:er|re)s?|mm|inches|inch|in|[\"″]|cm|seconds?|minutes?|%)(?!\w)",
                  normalized, text, flags=re.I)


def action_negated(text: str, position: int) -> bool:
    """Share negation across or/nor; new imperative/ambiguous clauses reset it."""
    before = re.split(r"[;.!?\n]|\b(?:and|but|then|however|instead)\b|,\s*(?=" + ACTION_VERBS + r"\b)",
                      text[:position], flags=re.I)[-1]
    negations = list(NEGATION.finditer(before))
    # Multiple operators are ambiguous: never silently discard an earlier one.
    if len(negations) != 1:
        return False
    span = before[negations[0].end():]
    def direct(fragment):
        fragment = re.sub(r"^\s*" + ACTION_VERBS + r"\b", "", fragment, flags=re.I)
        fragment = re.sub(r"\b" + PROHIBITED_OBJECTS + r"\b", "", fragment, flags=re.I)
        fragment = re.sub(r"\b(?:a|an|the|any)\b", "", fragment, flags=re.I)
        return re.fullmatch(r"[\s,]*(?:(?:or|nor)[\s,]*)?", fragment, flags=re.I) is not None
    if direct(span):
        return True
    branches = re.split(r"\b(?:or|nor)\b", span, flags=re.I)
    return len(branches) > 1 and all(re.match(r"\s*" + ACTION_VERBS + r"\b", branch, re.I)
                                     for branch in branches[:-1]) and direct(branches[-1])


class PrinterPolicy:
    def __init__(self, chunks: list[Chunk]):
        self.chunks = {c.chunk_id: c for c in chunks}
        self.entries = []
        for kind, doc, quote in QUOTES:
            chunk = next((c for c in chunks if c.doc_id == doc and quote in c.body), None)
            if chunk is None:
                raise ValueError(f"Printer policy source quote missing: {doc}")
            self.entries.append(PolicyEntry(kind, doc, chunk.chunk_id, quote))
        self.products = {"epson": ("Epson", "EpsonTM-T88VI", "Epson TM-T88VI", "TM-T88VI"),
                         "starmc": ("StarMC", "StarMC Print v2")}
        for family, aliases in self.products.items():
            doc = "system-specs/epson-printer.md" if family == "epson" else "system-specs/star-printer.md"
            source = " ".join(c.body for c in chunks if c.doc_id == doc)
            if not all(alias.casefold() in source.casefold() for alias in aliases):
                raise ValueError(f"Printer product alias missing in KB: {family}")
        self.product_patterns = {}
        for family, aliases in self.products.items():
            patterns = []
            for alias in aliases:
                words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", alias)
                parts = re.findall(r"[A-Za-z]+|\d+", words)
                patterns.append(re.compile(r"(?<!\w)" + r"[\s-]*".join(map(re.escape, parts)) + r"(?!\w)", re.I))
            self.product_patterns[family] = patterns

    def product_mismatch(self, text: str, asset: dict | None) -> bool:
        if not asset or asset.get("asset_type") != "Receipt Printer":
            return False
        make = re.sub(r"[\s-]+", "", asset.get("make", "")).casefold()
        actual = next((family for family in self.products if family in make), None)
        named = {family for family, patterns in self.product_patterns.items() if any(pattern.search(text) for pattern in patterns)}
        return actual is not None and bool(named - {actual})

    def before(self, docs: set[str], steps=()) -> str:
        entries = [e for e in self.entries if e.doc_id in docs and e.kind in {"prerequisite", "prohibition"}
                   and e.doc_id != "runbooks/printer-driver-reinstall.md" and e.doc_id != "system-specs/star-printer.md"]
        if any(any(not re.search(r"\b(?:no|not|never|without)\b",part,re.I) and re.search(
            r"jam|(?:remove|pull|extract|take out).{0,25}(?:paper|roll)",part,re.I
        ) for part in re.split(r"[.!?;\n]|\bbut\b",s.text)) for s in steps):
            entries += [e for e in self.entries if e.kind == "jam_stop"]
        if not entries:
            return ""
        return "Before you start\n" + "\n".join(f"- {e.quote} [{e.chunk_id}]" for e in entries)

    def prerequisite(self, text: str, docs: set[str]) -> bool:
        lowered = text.lower()
        return any(e.kind == "prerequisite" and e.doc_id in docs and (
            e.quote.lower() in lowered or ("power" in lowered and any(w in lowered for w in ("off", "down", "unplug"))))
            for e in self.entries)

    def paper_conflict(self, text: str, cited_ids: set[str]) -> bool:
        conflict_ids = {e.chunk_id for e in self.entries if e.kind == "conflict"}
        return bool(WIDTH.search(normalize_units(text)) or PAPER.search(text) or cited_ids & conflict_ids)

    def conflict_note(self) -> str:
        return "Documentation conflict: " + "; ".join(f"{e.quote} [{e.chunk_id}]" for e in self.entries if e.kind == "conflict")

    def ipa_conflict_note(self) -> str:
        return "Documentation conflict (IPA concentration): " + "; ".join(f"{e.quote} [{e.chunk_id}]" for e in self.entries if e.kind == "ipa_conflict")


def audience_restricted(text: str) -> bool:
    return bool(re.search(r"\b(?:driver|firmware)\b", text, re.I) and any(
        not action_negated(text, match.start()) for match in re.finditer(
            r"\b(?:install|reinstall|update|upgrade|flash|uninstall)\w*\b", text, re.I)))


def unsafe(text: str, ticket_text: str = "") -> bool:
    for clause in re.split(r"[.!?;\n]|\bthen\b", text, flags=re.I):
        patterns = [r"\b(?:metal tools?|scissors|sharp (?:objects?|tools?))\b", r"\bpull(?:\s+\w+){0,3}\s+forcefully\b",
                    r"\bskip.{0,30}clean uninstall", r"\bopen.{0,60}(?:powered on|power on|running)"]
        if re.search(r"head|clean|printer", clause, re.I): patterns.append(r"\bwater\b")
        if re.search(r"E010|red.{0,5}blinking", ticket_text, re.I):
            patterns.append(r"\b(?:operate|continue printing|use the printer)\b")
        for pattern in patterns:
            if any(not action_negated(clause, match.start()) for match in re.finditer(pattern, clause, re.I)):
                return True
    return False
