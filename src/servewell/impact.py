"""Veto model-proposed exact description quotes; never select or infer business impact."""
import re


SENTENCE = re.compile(r"(?<=[.!?])\s+")
# Clause boundaries inside a sentence; a reason clause ("because ...") is split off, never quoted as impact.
DELIMITER = re.compile(r";\s*|\s+-\s+|(?<!\d)\s*[–—]\s*(?!\d)|,\s*(?:and|but|so|which)\s+|,\s+|\s+(?:and|but|so)\s+|"
                       r"\s+(?:because|since|due to|as a result of)\s+", re.I)
# Whole-sentence disqualifiers: once a sentence carries another source, a guess or a wider scope, no clause
# of it is re-attributed to the requester as an asserted consequence; impact stays unknown instead.
SENTENCE_EXCLUDE = re.compile(
    r"\b(?:analyst|notes?:|according to|reported by|(?:support|IT|vendor|technician|manager|team|they|he|she|someone) "
    r"(?:said|says|thinks|reports?|reported|mentioned|believes?)|"                                      # other source
    r"suspect\w*|think|believe|maybe|might|could|would|may|possibly|probably|likely|seems?|appears?|"  # guesses
    r"perhaps|unsure|not sure|if|whether|doubt\w*|"
    r"plan\w*|intend\w*|going to|will|test\w*|estimat\w*|reports?|reported|manager|"     # proposals, tests, estimates, reports
    r"(?:all|every|other|multiple|several|many) (?:stores|shops|outlets|locations|sites|branches|restaurants|franchises)|"
    r"chain[- ]wide|region\w*)\b",
    re.I)
# Clause-local exclusion: an attempt or a negated clause is never impact; a separate consequence clause can be.
EXCLUDE = re.compile(
    r"\b(?:no|not|never|none|nobody|isn't|aren't|wasn't|weren't|hasn't|haven't|don't|doesn't|didn't|"  # negation
    r"tried|try|trying|already|restart\w*|reboot\w*|re-?install\w*|power[- ]?cycl\w*|cleared|clear(?:ing)? the|"
    r"replac\w*|reset\w*|updat\w*|checked|reseat\w*|unplug\w*|re-?plug\w*|contacted)",
    re.I)


# UI strings in quotes ('ServeWell-Business', 'Unable to connect') and device descriptors are not business words.
NOT_BUSINESS = re.compile(r"'[^']*'|\"[^\"]*\"|customer-facing", re.I)
def verified_impact(quote: str, description: str) -> str | None:
    """Model supplies the span; deterministic rules only veto, never select a replacement."""
    quote = " ".join(quote.split())
    description = " ".join(description.split())
    if not quote or quote not in description:
        return None
    # Inspect complete source sentences too: a cropped span cannot remove attribution/guess cues.
    start = description.index(quote)
    end = start + len(quote)
    offset = 0
    for sentence in SENTENCE.split(description):
        stop = offset + len(sentence)
        if offset < end and stop > start:
            if SENTENCE_EXCLUDE.search(NOT_BUSINESS.sub(" ", sentence)):
                return None
        offset = stop + 1
    for sentence in SENTENCE.split(quote):
        if SENTENCE_EXCLUDE.search(NOT_BUSINESS.sub(" ", sentence)):
            return None
        for a, b in _clauses(sentence):
            clause = sentence[a:b]
            if EXCLUDE.search(clause):
                return None
    return f'Requester states: "{quote}"'


def _clauses(sentence: str):
    start = 0
    for match in DELIMITER.finditer(sentence):
        yield start, match.start()
        start = match.end()
    yield start, len(sentence)
