"""Factual-source access shared by package validation and requester rendering."""
import re

from .intake import IncomingTicket
from .prompts import TriedStep

CODE_TOKEN = re.compile(r"(?<!\w)[A-Za-z0-9_]+(?:[.\-][A-Za-z0-9_]+)*(?!\w)")


def factual_sources(ticket: IncomingTicket, asset: dict | None, sla: dict, store: dict | None = None) -> list[str]:
    def values(value):
        if isinstance(value, dict):
            for child in value.values(): yield from values(child)
        elif isinstance(value, list):
            for child in value: yield from values(child)
        elif isinstance(value, (str, int, float)):
            yield str(value)
    return list(values([ticket.prompt_data("snapshot"), asset or {}, sla, store or {}]))


def code_supported(code: str, sources: list[str]) -> bool:
    """Exact code-syntax tokens (or a contiguous exact error-message sequence)."""
    wanted = CODE_TOKEN.findall(code)
    if not wanted:
        return False
    for source in sources:
        tokens = CODE_TOKEN.findall(source)
        if any(tokens[i:i+len(wanted)] == wanted for i in range(len(tokens)-len(wanted)+1)):
            return True
    return False


def verify_tried_steps(ticket: IncomingTicket, steps) -> tuple[list[TriedStep], list[dict]]:
    """Verify text against all visible requester sources and retain actual provenance."""
    sources = [("ticket.description", None, ticket.description), ("ticket.subject", None, ticket.subject)]
    sources += [("ticket_history", index, note.note) for index, note in enumerate(ticket.ticket_history)
                if note.timestamp <= ticket.observation_time]
    verified, rejected = [], []
    for step in steps:
        ordered = sorted(sources, key=lambda source: (source[0], source[1]) != (step.source_kind, step.history_index))
        matched = next(((kind, index) for kind, index, text in ordered if text and
                        code_supported(step.text.casefold(), [text.casefold()])), None)
        if matched is None:
            rejected.append({"text": step.text, "reason": "untraceable tried step"})
        else:
            note = next(text for kind, index, text in sources if (kind, index) == matched)
            status = history_action_status(note, step.text) if matched[0] == "ticket_history" else "done"
            verified.append(TriedStep(text=step.text, source_kind=matched[0], history_index=matched[1], status=status))
    return verified, rejected



ADVICE = re.compile(r"\b(?:advised|recommended|suggested|requested|asked(?:\s+\w+){0,2}\s+to|told to|instructed|please try|should)\b", re.I)
COMPLETED = re.compile(r"\b(?:tried|restarted|rebooted|power cycled|confirmed|performed|completed|attempted|checked|cleared|replaced|reseated)\b", re.I)


def history_action_status(note: str, action: str) -> str:
    """Advice governs a list until a completion clause; later completion must name this action."""
    def terms(text):
        aliases = {"restarted":"restart", "rebooted":"reboot", "checked":"check", "cleared":"clear",
                   "replaced":"replace", "reseated":"reseat", "cycled":"cycle"}
        return {aliases.get(w,w) for w in re.findall(r"[a-z]+",text.lower())} - set("the a an to it store printer pos terminal we and".split())
    wanted = terms(action)
    governing = "done"
    found = None
    for sentence in re.split(r"(?<=[.!?])\s+", note):
        governing = "done"
        for clause in re.split(r";\s*|,\s*|\b(?:and|but)\s+",sentence,flags=re.I):
            advice, completion = ADVICE.search(clause), COMPLETED.search(clause)
            if advice:
                governing = "advised"
            elif completion:
                governing = "done"
            exact = code_supported(action.casefold(),[clause.casefold()])
            same_completed = completion and not advice and wanted and wanted <= terms(clause)
            if exact or same_completed:
                found = governing
    # A copied span covering an entire advised list is still advice.
    if found is None:
        sentence = next((s for s in re.split(r"(?<=[.!?])\s+",note) if code_supported(action.casefold(),[s.casefold()])),note)
        return "advised" if ADVICE.search(sentence) else "done"
    return found
