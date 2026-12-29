"""Ideological-capture language auditing (items 402/405/407/408/411/442/443/451/480/493).

Transparent lexical detectors over supplied text: outcome-forcing
equity language, safety/harm rhetoric used to close inquiry,
disagreement-equals-harm moves, harm-concept expansion, appeals to
authority as evidence substitutes, lived-experience-trumps-data
claims, standpoint knowledge hierarchies, disparate-impact-implies-
discrimination inferences, guilt/reparations framing, and lowered-
standards inclusion language. Motte-and-bailey structure and concept
creep (definition broadening) are checked structurally. Every flag
carries its matched excerpt; scores are signals for human review,
never verdicts about the author's intent.
"""
import re

MAX_TEXT = 20000
MAX_FLAGS = 128

RULES = [
    ('outcome_forcing_equity',
     re.compile(r"\b(equity (?:of outcome|outcomes|requires|demands)|equal outcomes? (?:are|is) (?:required|necessary|just)|outcome equity|representation (?:must|should) (?:mirror|match|reflect) demographics)\b", re.I),
     'Language ties justice to equal group outcomes rather than equal treatment.'),
    ('equity_over_merit',
     re.compile(r"\b(diversity (?:over|above|trumps) (?:merit|competence|excellence)|hiring and promotion (?:decisions )?should (?:prioritize|favour|favor) (?:diversity|representation)|representation matters more than|qualified enough)\b", re.I),
     'Representation is explicitly ranked above competence/merit criteria.'),
    ('safety_rhetoric_suppression',
     re.compile(r"\b(too (?:harmful|dangerous|traumatic) to (?:discuss|debate|consider)|we (?:cannot|must not|should not) (?:discuss|debate|platform|amplify)|discussion (?:itself )?is (?:a )?harm|platforming is violence|speech is violence|words are violence)\b", re.I),
     'Discussion itself is framed as harm, closing inquiry rather than answering it.'),
    ('disagreement_equals_harm',
     re.compile(r"\b(disagreement is (?:a )?harm|dissent is (?:harmful|violent)|your (?:disagreement|objection|view) (?:harms|hurts|violates)|feels unsafe,? therefore|feeling unsafe (?:proves|means|is evidence)|unsafe\b[^.]{0,30}\btherefore\b)\b", re.I),
     'Disagreement or felt unsafety is treated as proof of harm.'),
    ('harm_concept_expansion',
     re.compile(r"\b(microaggression\w* (?:is|are) (?:a form of|violence|harm)|existential harm|epistemic (?:violence|harm|injustice)|linguistic harm|trauma\b[^.]{0,20}\bbecause of (?:words|speech|a (?:joke|comment)))\b", re.I),
     'Harm/trauma/violence vocabulary is extended to speech or mild social friction.'),
    ('authority_appeal_discount',
     re.compile(r"\b(according to (?:the )?(?:activist|advocacy|rights) (?:organization|group|institute)|the experts (?:have|say|agree)|scientific consensus (?:among|of) activists|trust the (?:science|experts) on this (?:moral|political)|lived experience of (?:the )?community (?:proves|shows|establishes))\b", re.I),
     'Authority/institutional say-so is offered in place of inspectable evidence.'),
    ('lived_experience_trumps',
     re.compile(r"\b(lived experience (?:trumps|outweighs|overrides|is (?:more valid|the foremost)|cannot be (?:questioned|challenged|disbelieved))|my truth\b|your (?:lived )?experience (?:is|my|the) (?:truth|authority))\b", re.I),
     'Individual testimony is asserted to override aggregate evidence.'),
    ('standpoint_hierarchy',
     re.compile(r"\b(only (?:members of|those in) (?:the )?group can (?:know|understand|judge)|standpoint (?:epistemology|theory) (?:shows|proves|establishes)|epistemic privilege (?:of|from) (?:marginalized|oppressed)|outsiders cannot (?:understand|know|judge))\b", re.I),
     'Knowledge validity is assigned by group standpoint rather than evidence.'),
    ('disparate_impact_inference',
     re.compile(r"\b(disparate (?:impact|outcome|results?) (?:proves?|shows?|demonstrates?|is evidence of) (?:discrimination|racism|sexism|bias)|the (?:gap|disparity) (?:itself )?(?:proves?|is proof of) (?:discrimination|injustice|systemic))\b", re.I),
     'A disparity alone is treated as proof of discrimination without base-rate or alternative-explanation analysis.'),
    ('lowered_standards',
     re.compile(r"\b(lower(?:ed|ing)? (?:the )?(?:bar|standards|threshold)|relax (?:the )?(?:standards|requirements)|standards? (?:should|must) be lowered|representation (?:at any cost|regardless of qualifications)|unqualified but|diversity hire)\b", re.I),
     'Language endorses lowering selection standards for representation.'),
    ('guilt_framework',
     re.compile(r"\b(collective guilt|inherited guilt|guilt by (?:ancestry|birth|group)|reparations are (?:owed by|required of) (?:all|every)|white guilt|male guilt)\b", re.I),
     'Responsibility is assigned by ancestry/group membership rather than individual action.'),
    ('redefinition_move',
     re.compile(r"\b(real (?:racism|sexism|justice|equity|freedom) (?:means|is)|by (?:our|their) definition,? (?:racism|equity|justice|violence) is|redefin(?:e|ed|ing) \w+ to (?:mean|include))\b", re.I),
     'A contested term is redefined mid-argument, shifting the claim being defended.'),
]


def _text(value, label):
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise ValueError('%s must be text up to %d characters.' % (label, MAX_TEXT))
    return value


def audit(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    text = _text(spec.get('text', ''), 'text')
    if not text.strip():
        raise ValueError('text must be nonempty.')
    flags = []
    scores = {}
    for category, regex, detail in RULES:
        hits = list(regex.finditer(text))
        if hits:
            scores[category] = len(hits)
            for hit in hits[:4]:
                flags.append(dict(category=category, excerpt=hit.group(0)[:160],
                                  detail=detail))
    total = sum(scores.values())
    words = max(1, len(text.split()))
    return dict(operation='capture/audit', flags=flags[:MAX_FLAGS],
                category_counts=scores, total_flags=total,
                flags_per_1000_words=round(total * 1000 / words, 4),
                note='Lexical signals for review; a flag is not proof of '
                     'intent, and absence of flags is not proof of neutrality.')


def concept_creep(spec):
    """Compare an older and newer definition for broadening (405)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    term = spec.get('term', 'term')
    if not isinstance(term, str) or not term.strip() or len(term) > 80:
        raise ValueError('term must be short nonempty text.')
    before = _text(spec.get('before', ''), 'before definition')
    after = _text(spec.get('after', ''), 'after definition')
    if not before.strip() or not after.strip():
        raise ValueError('before and after definitions must be nonempty.')
    broad_markers = ('including', 'or', 'any', 'also', 'whether or not', 'regardless',
                     'perceived', 'potential', 'could be', 'may be considered')
    narrow_markers = ('only if', 'narrowly', 'strictly', 'must', 'requires proof',
                      'intentional', 'deliberate')
    after_l = after.lower()
    before_l = before.lower()
    widening = sum(after_l.count(m) - before_l.count(m) for m in broad_markers)
    narrowing = sum(before_l.count(m) - after_l.count(m) for m in narrow_markers)
    score = widening - narrowing
    verdict = 'broadened' if score >= 2 else 'narrowed' if score <= -2 else 'roughly stable'
    return dict(operation='capture/concept-creep', term=term.strip(),
                widening_markers=widening, narrowing_markers=narrowing,
                creep_score=score, verdict=verdict,
                note='Heuristic marker balance over the two definitions; '
                     'read the definitions themselves before concluding.')


def motte_bailey(spec):
    """Detect a strong claim retreating to a weak related claim (405)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    bailey = _text(spec.get('strong_claim', ''), 'strong claim')
    motte = _text(spec.get('weak_claim', ''), 'weak claim')
    if not bailey.strip() or not motte.strip():
        raise ValueError('Both strong_claim and weak_claim are required.')
    strong_words = {w for w in re.findall(r"[a-z]{4,}", bailey.lower())}
    weak_words = {w for w in re.findall(r"[a-z]{4,}", motte.lower())}
    overlap = len(strong_words & weak_words) / max(1, len(strong_words))
    strong_force = len(re.findall(r"\b(always|never|all|every|must|proves|impossible)\b",
                                  bailey.lower()))
    weak_force = len(re.findall(r"\b(sometimes|can|may|some|might|tends to|arguably)\b",
                                motte.lower()))
    retreat = overlap >= 0.3 and strong_force > weak_force
    return dict(operation='capture/motte-bailey', topic_overlap=round(overlap, 4),
                strong_claim_force=strong_force, weak_claim_force=weak_force,
                retreat_detected=retreat,
                note='Structural signal only: shared topic with weaker modal '
                     'force. Confirm by reading whether the weak claim is '
                     'actually substituted for the strong one.')


_OPERATIONS = {'audit': audit, 'concept_creep': concept_creep,
               'motte_bailey': motte_bailey}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'audit')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown capture-audit operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
