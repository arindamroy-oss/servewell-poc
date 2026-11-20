"""Fact-conditioned criteria and negation-aware, source-quoted SOP fallback."""
import re
from .facts import code_supported

NEGATIVE = re.compile(r"\b(?:no|not|never|don't|do not|without|isn't|aren't|wasn't)\b", re.I)
STOP = set("the a an all after once following despite completing completed steps resolution l1 of and to is are on same network printer printers it we were been with".split())


def clauses(text):
    return re.split(r"[.!?;\n]|,|\b(?:but|however)\b", text, flags=re.I)


def escalation_requested(text):
    target = r"(?:escalat(?:e|ion)|remote diagnostics|on[- ]site (?:support|visit)|(?:a )?technician)"
    for clause in clauses(text):
        if NEGATIVE.search(clause) or re.search(r"\b(?:if|may|might|could|would|said|says|reported|according to)\b",clause,re.I): continue
        if re.search(r"\b(?:manager|analyst|technician|vendor|IT)\s+(?:requests?|requires?|needs?|recommend\w*|suggest\w*)",clause,re.I): continue
        if re.search(r"(?:please|\bwe\s+(?:need|require|request)|\brequest(?:ing)?|\brequire[sd]?|\bneed).{0,55}"+target,clause,re.I): return True
        if re.search(r"^\s*(?:immediate escalation|escalate (?:this|to)|send (?:us )?(?:a )?technician)\b",clause,re.I): return True
        if re.search(target+r".{0,20}\b(?:requested|required|needed)\b",clause,re.I): return True
    return False


def words(text):
    def stem(w):
        if w in {"cycled", "cycling"}: return "cycle"
        if w.endswith("ied"): return w[:-3]+"y"
        if w.endswith("ing"): return w[:-3]
        if w.endswith("ed"): return w[:-2]
        if w.endswith("s"): return w[:-1]
        return w
    return {stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP}


def positive_claim(pattern, text):
    for clause in clauses(text):
        m = re.search(pattern, clause, re.I)
        if m and not NEGATIVE.search(clause[:m.start()]): return True
    return False


POWER_FAIL = re.compile(
    r"\b(?:does not|doesn't|will not|won't|cannot|can't|is not|isn't|are not|aren't|not|fails to|fail to|unable to|is unable to)\s+(?:be\s+)?(?:power(?:ed|ing)?|turn(?:ed|ing)?|switch(?:ed|ing)?)\s+on\b",
    re.I)
POWER_OK = re.compile(r"\b(?:powers|powered|turns|turned|switches|switched)\s+on\b", re.I)
LED_FAIL = re.compile(r"\bleds?\b.{0,40}\b(?:non[- ]functional|not lit|unlit|not lighting|do not light|does not light|aren't lit|are not lit)\b|\b(?:non[- ]functional|not lit|unlit)\b.{0,25}\bleds?\b", re.I)
LED_OK = re.compile(r"\bleds?\b.{0,40}\b(?:are|is|stay|stays|remain|remains)\s+(?:lit|on|functional)\b", re.I)
SELF_FAIL = re.compile(r"\bself[- ]tests?\b.{0,40}\b(?:fails?|failed|does not print|doesn't print|will not print|won't print)\b", re.I)
SELF_OK = re.compile(r"\bself[- ]tests?\b.{0,40}\b(?:pass(?:es|ed)?|successful)\b", re.I)
COLLECT = re.compile(r"information to collect|before escalat", re.I)


def affirmed(pattern, part):
    match = pattern.search(part)
    return bool(match and not NEGATIVE.search(part[:match.start()]))


def state_claim_unsupported(text, sources):
    """Failure wording must be affirmed. A normal-state clause contradicts it."""
    for fail, normal in ((POWER_FAIL, POWER_OK), (LED_FAIL, LED_OK), (SELF_FAIL, SELF_OK)):
        if not fail.search(text):
            continue
        parts = [part for source in sources for part in clauses(source)]
        # A failure phrase is not also evidence that the device powers on normally.
        if any(affirmed(normal, part) and not fail.search(part) for part in parts) or not any(affirmed(fail, part) for part in parts):
            return True
    return False


def criterion_supported(text, ticket, attempts):
    visible = ticket.subject + " " + ticket.description
    history = [note.note for note in ticket.ticket_history if note.timestamp <= ticket.observation_time]
    sources = [visible, *history]
    tried = [s.text for s in attempts if s.status == "done"]
    if text.startswith("Worklog (ticket_history["):
        return False  # validated only through the attributed snapshot-history path
    if text == "Customer requests escalation": return escalation_requested(visible)
    # Negative failure claims need affirmative evidence of that failure, not merely
    # a normal-state sentence such as "no error lights" or a test not yet run.
    if state_claim_unsupported(text, sources):
        return False
    if re.search(r"\bdamage\b", text, re.I) and any(
        re.search(r"\b(?:no|not|without|n't)\b.{0,40}\bdamage\b", part, re.I)
        for source in sources for part in clauses(source)
    ):
        return False
    if re.search(r"\bblank\b|\bno output\b", text, re.I):
        if not any(positive_claim(r"\bblank\b|\bno output\b", s) for s in sources): return False
    # State assertions require evidence too, even without an after/once precondition.
    for claim in re.finditer(r"(?:printer )?LED (?:status )?(?:is|shows?|remains?)\s+(?:solid\s+)?\w+|multiple printers(?: on the same network)?(?: are affected)?|error code\s+[\w-]+", text, re.I):
        if claim[0].lower().startswith("error code"):
            code = claim[0].split()[-1]
            if not any(any(code_supported(code.lower(),[part.lower()]) and not NEGATIVE.search(part) for part in clauses(s)) for s in sources): return False
            continue
        wanted = words(claim[0])
        if not any(any(wanted and wanted <= words(part) and not NEGATIVE.search(part) for part in clauses(s)) for s in sources): return False
    conditional = re.search(r"\bif\s+(.+?)(?:,|\bthen\b|$)",text,re.I)
    if conditional:
        options = re.split(r"\bor\b",conditional[1],flags=re.I)
        def supported_condition(part):
            if re.search(r"jam.*(?:doesn't|does not|won't|will not).*clear",part,re.I):
                return any(re.search(r"(?:clear.*jam.*(?:unsuccessful|failed)|jam.*(?:persists|stuck|won't clear|unsuccessful))",s,re.I) for s in sources)
            wanted=words(part)-{"escalate","then"}
            return any(wanted and wanted <= words(c) and not NEGATIVE.search(c) for s in sources for c in clauses(s))
        if not any(supported_condition(part) for part in options): return False
    condition = re.search(r"\b(?:after|following|despite|once)\s+(.+)", text, re.I)
    if not condition: return True
    phrase = condition[1].strip(" .")
    if re.search(r"(?:all|completing).*L1.*steps|all Resolution steps", phrase, re.I):
        return False  # analyst completion is an attributed fallback, never a runbook precondition
    if re.fullmatch(r"(?:basic|L1) troubleshooting[.) ]*",phrase,re.I):
        return len({s.lower() for s in tried}) >= 2 and any(re.search(r"persist|without (?:resolution|success)|not resolv|unsuccessful",s,re.I) for s in sources)
    # Each conjunct can be supported by a different verified action; none may be inferred.
    for part in re.split(r"\band\b|,|/", phrase, flags=re.I):
        wanted = words(part)
        if not wanted: continue
        supported = False
        for attempt in tried:
            if NEGATIVE.search(attempt): continue
            actual = words(attempt)
            essential = wanted & {"reinstall", "density", "encoding", "firmware", "spooler"}
            shared = wanted & actual
            # A two-or-more-token conjunct needs two shared content tokens.
            # One shared word such as "restart" must not satisfy "spooler restart".
            if essential - actual or len(shared) < min(2, len(wanted)): continue
            if code_supported(part.lower().strip(), [attempt.lower()]) or len(shared)/len(wanted) >= .5:
                supported = True
                break
        if not supported: return False
    return True


def standalone_collection_label(line):
    stripped = line.strip()
    match = re.match(r"^(?:\d+[.)]\s+)?\*\*([^*]+)\*\*\s*:?\s*$", stripped) or re.match(r"^#{2,3}\s+(.+)$", stripped)
    return bool(match and COLLECT.search(match[1]))


def bullet_body(line):
    match = re.match(r"\s*(?:[-*]|\d+[.)])\s+(.+)", line)
    if not match:
        return None
    raw = match[1].strip()
    plain = raw.replace("**", "").strip()
    if COLLECT.search(plain):
        return None
    if plain.endswith(":") and "(" not in plain:
        return None
    return raw


def _section_heading(chunk):
    return chunk.heading.split(" / ")[-1]


def escalation_lines(chunk):
    """Criterion bullets only. Collection and procedure subsections end the list."""
    if not re.search(r"When to Escalate|Escalation Criteria", chunk.heading, re.I):
        return []
    if COLLECT.search(_section_heading(chunk)):
        return []
    lines = []
    for line in chunk.body.splitlines():
        if standalone_collection_label(line):
            break
        if re.match(r"^#{2,3}\s+", line.strip()) and re.search(r"resolution|procedure|troubleshooting", line, re.I):
            break
        item = bullet_body(line)
        if item:
            lines.append(item.replace("**", "").strip())
    return lines


def collection_items(chunk):
    """Verbatim bullets under a collection heading or a bold collection label."""
    active = bool(COLLECT.search(_section_heading(chunk)))
    items = []
    for line in chunk.body.splitlines():
        if standalone_collection_label(line):
            active = True
            continue
        if active and (item := bullet_body(line)):
            items.append(item)
    return items


def line_score(criterion, quote):
    plain = quote.replace("**", "").strip()
    if criterion.casefold() == plain.casefold():
        return 1
    wanted = words(criterion)
    if not wanted:
        return 0
    return len(wanted & words(plain)) / len(wanted)


def kb_criterion_supported(criterion, chunks):
    """Match escalation lines only. A better collection-bullet match is not a criterion."""
    best_line, best_collection, supported = 0, 0, False
    for cid in criterion.citations:
        chunk = chunks.get(cid)
        if chunk is None:
            continue
        for quote in escalation_lines(chunk):
            score = line_score(criterion.text, quote)
            best_line = max(best_line, score)
            if score >= .5:
                supported = True
        for item in collection_items(chunk):
            best_collection = max(best_collection, line_score(criterion.text, item))
    if best_collection >= best_line and best_collection >= .5:
        return False
    return supported


def collection_steps(criteria, chunks):
    """Up to six deduped items from the single most relevant cited runbook section."""
    from .prompts import Step
    chosen = None
    for criterion in criteria:
        for cid in criterion.citations:
            chunk = chunks.get(cid)
            if chunk is None or not chunk.doc_id.startswith("runbooks/"):
                continue
            sections = []
            for candidate in sorted((c for c in chunks.values() if c.doc_id == chunk.doc_id), key=lambda c: c.start_line):
                items = collection_items(candidate)
                if items:
                    sections.append((candidate, items))
            if not sections:
                continue
            chosen = next((pair for pair in sections if pair[0].chunk_id == cid), None)
            if chosen is None:
                chosen = next((pair for pair in sections if pair[0].start_line >= chunk.start_line), sections[0])
            break
        if chosen:
            break
    if chosen is None:
        return []
    chunk, items = chosen
    result, seen = [], set()
    for text in items:
        key = re.sub(r"\s+", " ", text.replace("**", "").casefold())
        if key in seen:
            continue
        seen.add(key)
        result.append(Step(text=text, citations=[chunk.chunk_id]))
        if len(result) == 6:
            break
    return result


def sentences(text):
    """Complete sentences, including a terminal ? . or !."""
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()]


def denies_current_error(sentence):
    """A sentence that says there is no error. 'No error lights' is a normal state, not this."""
    return bool(re.search(r"\bno error code\b|\bno error\b(?!\s+lights)", sentence, re.I))


def observed_clause(clause):
    """An error is observed only when the clause is not negated, hypothetical, or a question."""
    if re.search(r"\?|\b(?:if|unless|whether|should we|might|could|would|may)\b", clause, re.I):
        return False
    if re.search(r"\b(?:no|not|never|without|n't)\b.{0,40}\b(?:error|code)\b|\bno error\b", clause, re.I):
        return False
    return True


def error_terms(ticket):
    """Observed error strings. A denial, question, or hypothetical contributes none."""
    text = ticket.subject + "\n" + ticket.description
    visible = sentences(text)
    # Any sentence that denies a current error blocks the unknown-error fallback.
    if any(denies_current_error(sentence) for sentence in visible):
        return []
    terms = []
    for sentence in visible:
        if not observed_clause(sentence):
            continue
        for match in re.finditer(r"[\"']([^\"']{3,80})[\"']", sentence):
            quote = match[1].strip()
            if re.search(r"error|fault|alert|code|maintenance", quote + " " + sentence, re.I):
                terms.append(quote)
        terms += re.findall(r"\bE\d{3,}\b|\b0x[0-9A-Fa-f]{2,}\b", sentence)
        terms += [match[1].strip(" .") for match in re.finditer(r"\berror(?:\s+code)?\s*[:#-]\s*([A-Za-z0-9][\w ./-]{2,40})", sentence, re.I)]
    return [term for term in terms if term.casefold() not in {"error", "errors", "message", "code", "unknown"}]


def core_tokens(term):
    """Drop the suffix after a dash or colon, then codes and generic words."""
    head = re.split(r"\s+[-–—]\s+", term, maxsplit=1)[0]
    head = re.split(r":\s*", head, maxsplit=1)[0]
    head = re.sub(r"\b(?:e\d{3,}|0x[0-9a-f]{2,}|[a-z]+(?:-[a-z0-9]+)+)\b", " ", head.casefold())
    return [token for token in re.findall(r"[a-z0-9]+", head) if token not in {"error", "errors", "message", "messages", "code", "codes"}]


def phrase_known(term, library):
    """A documented core phrase, or any three-word run of it, is not an unknown code."""
    if term.casefold() in library:
        return True
    tokens = core_tokens(term)
    if len(tokens) >= 2 and " ".join(tokens) in library:
        return True
    return len(tokens) >= 3 and any(" ".join(tokens[index:index + 3]) in library for index in range(len(tokens) - 2))


def unknown_error_absent(ticket, chunks):
    terms = error_terms(ticket)
    if not terms:
        return False
    library = re.sub(r"\s+", " ", "\n".join(chunk.heading + "\n" + chunk.body for chunk in chunks.values()).replace("**", "").casefold())
    return all(not phrase_known(term, library) for term in terms)


def filter_criteria(criteria, ticket, attempts, chunks, *, fallback_chunk=None, history_chunk=None, task="fresh", kb_chunks=None):
    from .prompts import Step
    library = kb_chunks or chunks
    kept, dropped = [], []
    for c in criteria:
        if c.text == "undocumented_system" and c.citations == ["tool:version-matrix"]:
            kept.append(c)
        elif c in history_criteria(ticket, history_chunk, task): kept.append(c)
        elif c.text == "Customer requests escalation" and any(
            chunks.get(cid) and chunks[cid].doc_id == "sop/escalation-procedure.md" and c.text in chunks[cid].body for cid in c.citations
        ) and escalation_requested(ticket.subject + " " + ticket.description): kept.append(c)
        elif c.text == "Error code not in knowledge base" and any(
            chunks.get(cid) and chunks[cid].doc_id == "sop/escalation-procedure.md" and c.text in chunks[cid].body for cid in c.citations
        ) and unknown_error_absent(ticket, library): kept.append(c)
        elif not kb_criterion_supported(c, chunks): dropped.append({"text": c.text, "reason": "criterion_not_in_kb_escalation"})
        elif criterion_supported(c.text, ticket, attempts): kept.append(c)
        else: dropped.append({"text": c.text, "reason": "criterion_precondition_unsupported"})
    if not kept and escalation_requested(ticket.subject + " " + ticket.description):
        chunk = fallback_chunk or next((c for c in chunks.values() if c.doc_id == "sop/escalation-procedure.md" and "Customer requests escalation" in c.body), None)
        if chunk: kept.append(Step(text="Customer requests escalation", citations=[chunk.chunk_id]))
    if not kept and not escalation_requested(ticket.subject + " " + ticket.description):
        kept = history_criteria(ticket, history_chunk, task)
    if not kept and unknown_error_absent(ticket, library):
        chunk = next((c for c in library.values() if c.doc_id == "sop/escalation-procedure.md" and "Error code not in knowledge base" in c.body), None)
        if chunk:
            kept = [Step(text="Error code not in knowledge base", citations=[chunk.chunk_id])]
    return kept, dropped


def history_criteria(ticket, chunk, task):
    """Analyst assessment only; never proof that every runbook step was performed."""
    from .prompts import Step
    if task != "snapshot" or chunk is None: return []
    result=[]
    for index,note in enumerate(ticket.ticket_history):
        if note.timestamp > ticket.observation_time or not re.search(r"L[12]|analyst|support|technician",note.actor,re.I): continue
        for sentence in re.split(r"(?<=[.!?])\s+",note.note):
            if re.search(r"\b(?:no|not|never|don't|without)\b.{0,25}escalat|\b(?:if|may|might|could|would)\b",sentence,re.I): continue
            escalation=re.search(r"(?:escalat\w*\s+to\s+L2|recommend\w*.{0,25}(?:L2|escalation))",sentence,re.I)
            completed=re.search(r"L1 (?:troubleshooting|steps).{0,20}(?:completed|done|exhausted)",sentence,re.I)
            unresolved=re.search(r"persist|without resolution|unsuccessful|not resolv",sentence,re.I)
            if escalation or (completed and unresolved):
                result.append(Step(text=f'Worklog (ticket_history[{index}]) states: "{sentence}"',citations=[chunk.chunk_id]))
    return result
