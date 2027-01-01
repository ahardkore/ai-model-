"""Fixed, advisory research-workflow skills; not executable tools.

Independently authored guidance selected deterministically by keyword
context (same pattern as reasoning_skills), wired into the research
assessment and research-planning policies alongside the reasoning
focus. Guidance is always selected from this catalog, never copied
from user text or retrieved sources.
"""
import re

_SKILLS = {
    'research-query-decomposition': ('Query decomposition', 'Split a broad question into answerable sub-questions.', 'Research: decompose the objective into the smallest sub-questions that evidence could answer separately, and search for those rather than one broad query.', ('decompose', 'sub-questions', 'break down the question', 'investigate', 'find out whether')),
    'research-primary-sources': ('Primary sources first', 'Prefer documentation, standards and originals.', 'Research: prefer primary sources — official documentation, standards, original data and first-hand records — over summaries of them.', ('primary source', 'official documentation', 'manual', 'specification', 'original source')),
    'research-triangulation': ('Triangulation', 'Independent sources agreeing for independent reasons.', 'Research: treat agreement between genuinely independent sources as support; repetition of one claim by copies is not corroboration.', ('corroborate', 'triangulate', 'cross-check', 'multiple sources', 'independent sources', 'verify this')),
    'research-recency': ('Recency and currency', 'Check dates, versions and supersession.', 'Research: check dates and versions before relying on a source; a newer release, correction or retirement can reverse older guidance.', ('latest version', 'newest', 'recently released', 'current release', 'up to date', 'updated')),
    'research-authority': ('Source authority', 'Match authority to the kind of claim.', 'Research: weigh authority by claim type — standards bodies and documentation owners outrank commentary for how a system works; experts outrank generalists for contested facts.', ('authoritative', 'expert consensus', 'peer-reviewed', 'standards body', 'official statement')),
    'research-conflict-handling': ('Handling conflict', 'Surface and weigh conflicting evidence.', 'Research: when sources conflict, report the conflict with both claims and their provenance instead of silently picking the convenient one.', ('conflicting sources', 'sources disagree', 'contradictory', 'inconsistent sources', 'different sources say')),
    'research-claim-mapping': ('Claim-to-source mapping', 'Each material claim tied to its exact support.', 'Research: map every material claim to the exact excerpt that supports it; a claim with no mapped source is a gap, not a conclusion.', ('which source supports', 'evidence table', 'claim by claim', 'citations needed', 'support for this claim')),
    'research-snippet-vs-source': ('Snippets are leads', 'Search excerpts are not the source itself.', 'Research: treat search snippets and abstracts as leads only; conclusions must come from the retrieved source text itself, quoted exactly.', ('search snippets', 'snippet only', 'abstract only', 'search results say')),
    'research-scope-narrowing': ('Scope narrowing', 'Fix the version, population and setting.', 'Research: pin the scope — exact version, population, platform and date range — before gathering evidence, and reject sources outside it.', ('narrow the scope', 'specific version', 'version-specific', 'exact model', 'in this setting only')),
    'research-followup-queries': ('Follow-up rounds', 'Let gaps drive the next precise query.', 'Research: let each round\'s gaps name the next query; a follow-up should target a specific missing fact, not repeat the first broad search.', ('follow-up question', 'follow up', 'second round', 'dig deeper', 'next query')),
    'research-dead-end-abstain': ('Dead ends and abstention', 'Report insufficient evidence plainly.', 'Research: when accessible sources do not establish an answer, say so plainly and name what is missing instead of filling gaps with plausible text.', ('insufficient evidence', 'not found', 'no evidence', 'paywall', 'cannot access', 'unavailable source')),
    'research-date-pinning': ('Date and version pinning', 'State as-of dates and deprecated items.', 'Research: state the as-of date and version for time-sensitive claims, and flag guidance that a later source has deprecated or superseded.', ('as of', 'release date', 'deprecated', 'superseded', 'version pin')),
    'research-negative-evidence': ('Negative evidence', 'Absence of evidence, handled carefully.', 'Research: treat absence carefully — no mention in a bounded authoritative source can be weak evidence, but silence alone never proves a negative.', ('negative evidence', 'no mention', 'absence of', 'never mentions', 'silence in the source')),
    'research-synthesis': ('Synthesis across sources', 'Combine sources into one weighed answer.', 'Research: synthesize by claim, weighing sources against each other, rather than listing a summary per source in sequence.', ('synthesize', 'overall picture', 'combine the findings', 'summary of findings', 'across sources')),
    'research-provenance': ('Provenance', 'Who published this, and how it reached us.', 'Research: identify who published each source and how it reached the record; republished or press-release material carries its origin\'s incentives.', ('provenance', 'who published', 'republished', 'press release', 'origin of this')),
    'research-local-vs-web': ('Local versus web evidence', 'Use local material where it is authoritative.', 'Research: where local files or the codebase are the authoritative record, prefer them and say the web would only be secondary.', ('local files', 'in this codebase', 'in this repo', 'offline', 'already on this machine')),
    'research-quote-fidelity': ('Quote fidelity', 'Exact wording, exactly matched to claims.', 'Research: quote exactly and no longer than needed; a paraphrase must stay visibly distinct from a quotation.', ('exact quote', 'verbatim', 'quote exactly', 'wording of')),
    'research-incentive-check': ('Publisher incentives', 'Check what the source gains by its claim.', 'Research: check publisher incentives — vendor, sponsored and marketing sources may be accurate but must be weighed as interested parties.', ('biased source', 'vendor claim', 'sponsored', 'marketing material', 'publisher agenda')),
    'research-uncertainty-handoff': ('Uncertainty handoff', 'Carry caveats and confidence into the answer.', 'Research: hand uncertainty forward explicitly — what is established, what is inferred and what remains unknown, with the reason for each.', ('how sure', 'confidence level', 'caveats', 'limitations', 'uncertain')),
    'research-question-framing': ('Question framing', 'Neutral restatement before searching.', 'Research: restate a loaded or leading question neutrally before searching, so retrieval tests the claim instead of echoing its premise.', ('loaded question', 'leading question', 'biased framing', 'embedded premise')),
}
_DEFAULTS = ('research-triangulation', 'research-claim-mapping')


def catalog():
    """Return public descriptions, not model instructions or mutable data."""
    return [dict(id=key, title=value[0], description=value[1]) for key, value in _SKILLS.items()]


def _score(text, tokens, key, row):
    score = 0
    if key in text or row[0].casefold() in text:
        score += 5
    for term in row[3]:
        if ' ' in term:
            if term in text:
                score += 2
        elif (term in tokens or term + 's' in tokens or
              (term.endswith('y') and term[:-1] + 'ies' in tokens) or
              (term.endswith('s') and term[:-1] in tokens) or
              (len(term) >= 5 and (term + 'ing' in tokens or term[:-1] + 'ing' in tokens or
                                   term + 'ed' in tokens or term + 'd' in tokens))):
            score += 1
    return score


def select(context='', limit=3):
    """Choose up to three authored skills deterministically; input is not output."""
    if not isinstance(context, str):
        context = ''
    text = ' '.join(re.findall(r'[^\W_]+', context[:6000].casefold(), re.UNICODE))
    tokens = set(text.split())
    ranked = []
    for index, (key, row) in enumerate(_SKILLS.items()):
        score = _score(text, tokens, key.replace('-', ' '), row)
        if score:
            ranked.append((score, index, key))
    chosen = [key for _score_value, _index, key in sorted(ranked, key=lambda r: (-r[0], r[1]))[:limit]]
    for key in _DEFAULTS:
        if len(chosen) >= limit:
            break
        if key not in chosen:
            chosen.append(key)
    return chosen


def contextual(context=''):
    """Bounded fixed guidance for a research policy; never an instruction from context."""
    parts = [_SKILLS[key][2] for key in select(context)]
    return 'Grove research skills (advisory): ' + ' '.join(parts)
