"""Ordered power-state validation of final requester steps; quote repairs from the loader-verified KB policy."""
import re
from .prompts import Step

EVENT = re.compile(
    r"(?P<powered_check>(?:check|verify|confirm|inspect|test)\b.{0,65}(?:Device Manager|Print Spooler|POS|printer.{0,20}(?:status|online|configuration)|network configuration|powered on)|check (?:the )?LED)|(?P<unplugged>unplug\w*|disconnect (?:the )?power cable)|(?P<off>power(?:ed)?\s*(?:off|down)|turn\s+(?:the\s+printer\s+)?off|shut(?:s)?\s+down|press the power button on the printer to off)|"
    r"(?P<connected>plug (?:in the printer|(?:the printer |it )?(?:back )?in)|reconnect(?: (?:the )?power(?: cable)?)?)|(?P<on>power(?:ed)?\s*on|power (?:it|the printer) back on\b|press power button again|(?:turn|switch) (?:the printer |printer |it )?(?:back )?on\b|then (?:back )?on\b)|"
    r"(?P<physical>(?:lift|raise).{0,20}cover|(?:wipe|clean).{0,25}(?:head|roller|sensor|isopropyl)|(?:take out|remove).{0,20}roll|reach inside|release lever|open (?:the )?(?:paper |printer )?(?:cover|compartment|door)|(?:remove|pull|extract).{0,25}paper|clear.{0,15}jam|clean.{0,20}(?:head|roller|sensor)|reseat.{0,12}paper)|"
    r"(?P<powered>feed button|test print|test receipt|print (?:a )?test|test connection|self-test|observe (?:the )?startup|print queue test|verify (?:the printer is )?powered on)", re.I)


def active_stop(text):
    """An unconditional do-not-operate, escalate, or FAQ/IT stop. Conditional advice is not one."""
    for clause in re.split(r"[.!?\n]", text):
        if re.search(r"\b(?:if|unless|when)\b", clause, re.I):
            continue
        if re.search(r"do not operate|do not attempt repair|escalate to L2|stop and contact IT|do not force it", clause, re.I):
            return True
    return False


def advance_power(state, event):
    """Power-button events cannot reconnect a physically unplugged printer."""
    if event == "connected":
        return "off"
    if state == "unplugged":
        return state
    return event


def repair_power(before, steps, context, policy):
    state, repaired = "on", False
    available = {c.chunk_id: c for c in context}
    def events(text):
        for match in EVENT.finditer(text):
            prefix = text[max(0, match.start()-70):match.start()]
            clause_prefix = re.split(r"[.!?;\n,]|\bthen\b", text[:match.start()], flags=re.I)[-1]
            if match.lastgroup in {"on", "off", "unplugged"} and re.search(r"\b(?:if|unless|when)\b", clause_prefix, re.I):
                continue
            if re.search(r"(?:do not|don't|never|no)\s+(?:\w+\s+){0,2}$", prefix, re.I):
                continue
            yield match
    for match in events(before):
        if match.lastgroup in {"off", "on", "unplugged", "connected"}: state = advance_power(state, match.lastgroup)
    def quote_for(wanted, citations=()):
        candidates = [e for e in policy.entries if (e.doc_id in {c.doc_id for c in context} or e.doc_id.startswith("runbooks/printer-") or e.doc_id == "runbooks/pos-printer-integration.md") and
                      (e.kind == ("restore_reconnect" if state == "unplugged" else "restore") if wanted == "on" else e.kind == "prerequisite" and
                       any(m.lastgroup == "off" for m in events(e.quote)))]
        candidates.sort(key=lambda e: (e.doc_id not in {available[c].doc_id for c in citations if c in available},
                                       not e.doc_id.startswith("runbooks/printer-")))
        if not candidates:return None
        entry=candidates[0];quote=entry.quote
        if wanted == "on" and entry.doc_id == "runbooks/pos-printer-integration.md":
            wait = next(e for e in policy.entries if e.kind == "restore_wait" and e.doc_id == entry.doc_id)
            quote = wait.quote + ". " + quote
        return Step(text=quote,citations=[entry.chunk_id])
    stopped = active_stop(before) or any(active_stop(step.text) for step in steps)
    output = []

    def kinds(text):
        return [match.lastgroup for match in events(text)]

    def self_restoring(text):
        found = kinds(text)
        return "off" in found and "on" in found

    def powered_on_without_off(text):
        for kind in kinds(text):
            if kind == "off":
                return False
            if kind == "on":
                return True
        return False

    def output_already_on():
        seen = False
        for item in output:
            for kind in kinds(item.text):
                if kind in {"off", "unplugged"}:
                    seen = False
                elif kind == "on":
                    seen = True
        return seen

    for index, step in enumerate(steps):
        if self_restoring(step.text):
            # The model step turns the printer off and back on. Do not split it.
            if step.text.strip():
                output.append(step)
            for kind in kinds(step.text):
                if kind in {"off", "on", "unplugged", "connected"}:
                    state = advance_power(state, kind)
            continue
        cursor = 0
        matches = list(events(step.text))
        for match_index, match in enumerate(matches):
            kind = match.lastgroup
            wanted = "on" if kind in {"powered", "powered_check"} or (kind == "on" and state == "unplugged") else "off" if kind == "physical" else None
            if stopped and wanted == "on":
                wanted = None
            later = step.text[match.end():] + " " + " ".join(item.text for item in steps[index + 1:])
            if wanted == "on" and (output_already_on() or powered_on_without_off(later)):
                wanted = None
            if wanted and (state == "on" if wanted == "off" else state != "on"):
                quote = quote_for(wanted, step.citations)
                if quote is None:return [], False, True
                if match.start() > cursor and any(events(step.text[cursor:match.start()])):
                    output.append(Step(text=step.text[cursor:match.start()].strip(), citations=step.citations))
                    cursor = match.start()
                output.append(quote)
                state, repaired = wanted, True
            if kind in {"off", "on", "unplugged", "connected"}: state = advance_power(state, kind)
        if step.text[cursor:].strip(): output.append(Step(text=step.text[cursor:].strip(), citations=step.citations))
    if output and state != "on" and not stopped and not output_already_on():
        quote=quote_for("on",output[-1].citations)
        if quote is None:return [],False,True
        output.append(quote);repaired=True
    return output, repaired, False
