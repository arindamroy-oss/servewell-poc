"""Source-quoted blank-output and paper reload repairs, before power sequencing."""
import re
from .prompts import Step
from .printer_policy import action_negated

TEST_PRINT = re.compile(r"test print|test receipt|print (?:a )?test|feed button|(?:press|use|push).{0,20}\bfeed\b|\bfeed (?:the )?paper\b", re.I)
# The consumable roll only. A holder, guide, sensor, or roller is a component.
_ROLL = r"rolls?\b(?!\s*(?:holder|guide|sensor)\b)"
PAPER_ROLL = r"(?:(?:paper|receipt|thermal)\s+" + _ROLL + r"|\b" + _ROLL + r")"
RELOAD = re.compile(
    r"\b(?:reload|insert|load|replace|reseat)(?:ed|ing)?\b.{0,40}(?:" + PAPER_ROLL + r"|(?<!roll )\bpaper\b(?!\s*(?:guide|sensor|holder|roll\s+holder)\b))",
    re.I)
REMOVE = re.compile(r"(?:remove|take out|release).{0,40}" + PAPER_ROLL + r"|(?:paper|receipt|thermal)\s+" + _ROLL + r".{0,25}remov", re.I)
HEAD_OBJECT = r"\b(?:thermal(?:[\s-]+print)?|print)[\s-]*heads?\b"


def blank_only(ticket):
    text = ticket.subject + " " + ticket.description
    return bool(re.search(r"blank|no (?:text|output)|prints? nothing", text, re.I) and not re.search(r"garbled|corrupt|unreadable|random (?:symbols|characters)", text, re.I))


def encoding_step(text):
    return bool(re.search(r"encoding|\bJIS\b|code[- ]?page", text, re.I))


def _head_action(text):
    return any(not action_negated(text, match.start()) and not re.search(
        r"(?:do not|don't|never)\s+(?:attempt\s+to\s+)?$", text[:match.start()], re.I
    ) for match in re.finditer(
        r"(?:clean|wip)(?:e|es|ed|ing)?\w*[^.]{0,80}" + HEAD_OBJECT
        + r"|" + HEAD_OBJECT + r"[^.]{0,50}(?:clean|wip)"
        r"|99%\s*isopropyl", text, re.I))


def head_cleaning(text):
    """Thermal-head cleaning, including a later sentence that cleans "it". Roller-only steps stay."""
    if re.search(r"\brollers?\b", text, re.I) and not re.search(HEAD_OBJECT, text, re.I):
        return False
    if _head_action(text):
        return True
    named = False
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if re.search(r"\brollers?\b", sentence, re.I) and not re.search(HEAD_OBJECT, sentence, re.I):
            continue
        if re.search(HEAD_OBJECT, sentence, re.I):
            named = True
            continue
        action = re.search(r"\b(?:clean|wip)\w*\b.{0,40}(?:\bit\b|isopropyl)", sentence, re.I)
        if named and action and not action_negated(sentence, action.start()):
            return True
    return False


def repair_paper(steps, policy, *, orientation=False):
    output, removed, oriented, repaired = [], False, False, False
    def quote(kind):
        entry = next(e for e in policy.entries if e.kind == kind)
        return Step(text=entry.quote, citations=[entry.chunk_id])
    for step in steps:
        cursor = 0
        for match in re.finditer(REMOVE.pattern + "|" + RELOAD.pattern + "|" + TEST_PRINT.pattern, step.text, re.I):
            if action_negated(step.text, match.start()): continue
            event = match[0]
            if REMOVE.search(event): removed = True
            elif RELOAD.search(event): removed = False
            elif TEST_PRINT.search(event):
                if removed:
                    # Split a multi-action step so the reload is after removal,
                    # never before a later removal in the same model item.
                    if match.start() > cursor:
                        output.append(step.model_copy(update={"text": step.text[cursor:match.start()].strip()}))
                        cursor = match.start()
                    output.append(quote("reload")); removed, repaired = False, True
                if orientation and not oriented:
                    output.append(quote("orientation")); oriented, repaired = True, True
        if "shiny side down" in step.text.lower(): oriented = True
        if step.text[cursor:].strip(): output.append(step.model_copy(update={"text": step.text[cursor:].strip()}))
    if removed: output.append(quote("reload")); repaired = True
    if orientation and not oriented:
        output.insert(0, quote("orientation")); repaired = True
    return output, repaired
