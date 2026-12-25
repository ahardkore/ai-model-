"""Bounded, transparent ranking and disagreement hints for local evidence."""
from decimal import Decimal
import re


SYNONYMS = {'car':'automobile', 'automobile':'car', 'buy':'purchase', 'purchase':'buy',
            'battery':'cell', 'cell':'battery', 'hot':'temperature', 'temperature':'thermal', 'thermal':'temperature',
            'ram':'memory', 'memory':'ram', 'speed':'velocity', 'velocity':'speed',
            'service':'maintenance', 'maintenance':'service', 'error':'failure', 'failure':'error',
            'fix':'repair', 'repair':'fix', 'config':'configuration', 'configuration':'config',
            'login':'authentication', 'authentication':'login', 'lookup':'search', 'search':'lookup'}
STOP = set(('a an and are as at be been by can could did do does for from had has have how i in into is it its '
            'me my of on or our please should tell than that the their there these this those to was were what when '
            'where which who why will with would you your').split())
NUMBER = re.compile(r'(?<![\w.])(-?\d{1,32}(?:\.\d{1,32})?)\s*([A-Za-zµμ°%][A-Za-z0-9/²³°µμ%_-]{0,12})(?=\W|$)')


def words(text):
    return re.findall(r'[^\W_]+', text.casefold(), re.UNICODE)


def variants(word):
    """Small predictable plural/singular alternatives; not a language model."""
    result = [word]
    if len(word) > 3 and word.endswith('ies'):
        result.append(word[:-3]+'y')
    elif len(word) > 3 and word.endswith(('ches','shes','xes','zes','sses')):
        result.append(word[:-2])
    elif len(word) > 3 and word.endswith('s') and not word.endswith(('ss','us','is')):
        result.append(word[:-1])
    if len(word) > 2 and word.isalpha():
        if word.endswith('y') and word[-2] not in 'aeiou':
            result.append(word[:-1]+'ies')
        elif word.endswith(('ch','sh','x','z','ss')):
            result.append(word+'es')
        elif not word.endswith('s'):
            result.append(word+'s')
    return list(dict.fromkeys(result))


def terms(question):
    if not isinstance(question, str) or not question.strip() or len(question) > 2000:
        raise ValueError('Use an evidence question of 1–2,000 characters.')
    return list(dict.fromkeys(word for word in words(question) if word not in STOP))[:16]


def expanded(meaningful):
    # Keep every original term before expansions, and interleave alternatives
    # so an early plural cannot crowd out a later term's useful synonym.
    result=list(dict.fromkeys(meaningful))
    for index in range(3):
        for word in meaningful:
            choices=([SYNONYMS[word]] if word in SYNONYMS else []) + [variant for variant in variants(word) if variant!=word]
            if index<len(choices) and choices[index] not in result:result.append(choices[index])
    return result[:16]


def _groups(meaningful):
    groups = []
    for word in meaningful:
        variants_for_word = variants(word)
        synonym = SYNONYMS.get(word)
        if synonym:
            variants_for_word.extend(variants(synonym))
        groups.append((word, set(variants_for_word)))
    return groups


def matches(meaningful, text):
    tokens = set(words(text))
    groups = _groups(meaningful)
    matched = [word for word, group in groups if tokens.intersection(group)]
    direct = sum(word in tokens for word, _ in groups)
    return matched, direct


def _phrase(meaningful, text):
    if len(meaningful) < 2:
        return False
    tokens = words(text)
    return any(tokens[index:index+len(meaningful)] == meaningful for index in range(len(tokens)-len(meaningful)+1))


def _strict_queries(meaningful):
    original=' '.join(meaningful)
    queries=[original]
    # Bounded single-term substitutions preserve exact multi-term candidates
    # even when the source uses an alias (e.g. car/automobile).
    for index,word in enumerate(meaningful):
        if word in SYNONYMS and len(queries)<4:
            alternative=meaningful[:];alternative[index]=SYNONYMS[word]
            value=' '.join(alternative)
            if value not in queries:queries.append(value)
    if len(meaningful)>1 and any(word in SYNONYMS for word in meaningful):
        all_aliases=' '.join(SYNONYMS.get(word,word) for word in meaningful)
        if all_aliases not in queries:queries.append(all_aliases)
    return queries[:5]


def retrieve(config, question):
    from knowledge import search
    meaningful = terms(question)
    if not meaningful:
        return [], [], []
    query = expanded(meaningful)
    paths = dict.fromkeys(path for path in (config.get('index','knowledge.db'), config.get('studio_index')) if path)
    rows, seen = [], set()
    for path in paths:
        # Explicit strict searches protect multi-term relevance against a repeated
        # common word. Broad lexical search remains available for partial evidence.
        candidates = []
        if len(meaningful)>1 or query!=meaningful:
            for strict in _strict_queries(meaningful):
                candidates += search(path, strict, limit=12, all_terms=True, semantic=False)
        candidates += search(path, ' '.join(query), limit=12)
        for source, body in candidates:
            if not isinstance(source,str) or not isinstance(body,str) or not body.strip():
                continue
            key = (source, body)
            if key not in seen:
                rows.append((source, body))
                seen.add(key)
    def rank(row):
        source, body = row
        matched, direct = matches(meaningful, body)
        title = matches(meaningful, source)[0]
        return (len(matched), len(matched) == len(meaningful), _phrase(meaningful, body), direct,
                min(len(title), 3), -len(body))
    # Preserve index/FTS order for ties; never let an irrelevant excerpt push
    # out a matching one. Lexical evidence is not semantic verification.
    ranked = sorted(rows, key=rank, reverse=True)
    return ranked[:5], meaningful, query


def _subject(value):
    words_in_subject = words(value)
    while words_in_subject and words_in_subject[0] in ('a','an','the','its','our','their','reported','measured','current'):
        words_in_subject.pop(0)
    return ' '.join(words_in_subject[-4:])


def disagreements(hits):
    observations = {}
    relation=re.compile(r'\b([A-Za-z][A-Za-z0-9 _-]{0,70}?)\s*(?:(?:\s+(?:is|was|are|were|equals?)\s+(?:(?:equal\s+to|measured\s+at|reported\s+as)\s+)?)|[:=]\s*)',re.I)
    for index, (source, body) in enumerate(hits, 1):
        for clause in re.split(r'[!?;]+|\.(?=\s|$)|\n+', body):
            # Keep the nearest words before the relation, not preceding sentences.
            for match in relation.finditer(clause):
                subject = _subject(match.group(1))
                number = NUMBER.match(clause, match.end())
                if not subject or not number:
                    continue
                value, unit = number.groups()
                key = (subject, unit.casefold())
                values = observations.setdefault(key, {})
                canonical = Decimal(value)
                if canonical not in values:
                    values[canonical] = (value, unit, [])
                if index not in values[canonical][2]:
                    values[canonical][2].append(index)
    results = []
    for (subject, _), values in observations.items():
        if len(values) > 1:
            results.append((subject, list(values.values())))
    return results
