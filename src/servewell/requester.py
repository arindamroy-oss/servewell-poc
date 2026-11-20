"""Deterministic store-staff summary and rendering of validated action steps."""
import json
import re

RENDER_VERSION = "requester-v8"

from .facts import code_supported, verify_tried_steps
from .printer_policy import IPA_LINE, WIDTH, WIDTH_LINE, audience_restricted, normalize_units, unsafe


def render_reply(ticket, triage, before: str, steps, *, tried=(), paper_conflict=False, ipa_conflict=False) -> str:
    source = ticket.subject + " " + ticket.description
    symptoms = triage.symptoms if triage else [ticket.subject or ticket.description]
    symptoms = [part.strip() for s in symptoms for part in re.split(r"[;.]|\bbut\b", s, flags=re.I)]
    factual = [text for text in symptoms if text and code_supported(text.casefold(), [source.casefold()])
               and not re.search(r"powers? on|feeds? (?:paper )?normally|no error lights", text, re.I)
               and not unsafe(text) and not audience_restricted(text) and not WIDTH.search(normalize_units(text))]
    symptom = "; ".join(factual)[:300] or ticket.subject[:300] or "a printer issue requiring support"
    lines = [f"You reported: {json.dumps(symptom, ensure_ascii=False)}.",
             f"Your affected asset: {json.dumps(ticket.asset_id or 'not yet verified')}."]
    records = verify_tried_steps(ticket, tried)[0]
    verified = [step.text for step in records if step.status == "done"]
    lines.append("You already reported trying: " + ("; ".join(json.dumps(t, ensure_ascii=False) for t in verified)
                                                   if verified else "no verified attempts recorded") + ".")
    advised = [step.text for step in records if step.status == "advised"]
    if advised:
        lines.append("Support previously suggested (not yet confirmed done): " + "; ".join(json.dumps(t, ensure_ascii=False) for t in advised) + ".")
    if before.strip():
        lines.append(before)
    lines += [f"{i}. {step.text} [{', '.join(step.citations)}]" for i, step in enumerate(steps, 1)]
    if paper_conflict:
        lines.append(WIDTH_LINE)
    if ipa_conflict:
        lines.append(IPA_LINE)
    lines.append("If the problem continues after these steps, reply to this ticket with exactly what you see (any message on screen, or what the receipt looks like) and do not try further fixes.")
    return normalize_display("\n".join(lines), strip_chunks=True)


def normalize_display(text: str, *, strip_chunks=False) -> str:
    labels = r"C\d+(?:\s*,\s*C\d+)*"
    pattern = r"\[(?:[^\]\n]*#[^\]\n]*|" + labels + r")\]" if strip_chunks else r"\[" + labels + r"\]"
    text = re.sub(pattern, "", text).replace("**", "")
    text = re.sub(r"[ \t]+([.,;:!?])", r"\1", text)
    return "\n".join(line.rstrip() for line in text.splitlines())
