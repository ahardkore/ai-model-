"""Bounded, transparent ranking and disagreement hints for local evidence."""
from decimal import Decimal
import re


SYNONYMS = {'car':'automobile', 'automobile':'car', 'buy':'purchase', 'purchase':'buy',
            'battery':'cell', 'cell':'battery', 'hot':'temperature', 'temperature':'thermal', 'thermal':'temperature',
            'ram':'memory', 'memory':'ram', 'speed':'velocity', 'velocity':'speed'}
STOP = set(('a an and are as at be been by can could did do does for from had has have how i in into is it its '
            'me my of on or our please should tell than that the their there these this those to was were what when '
            'where which who why will with would you your').split())
NUMBER = re.compile(r'(?<![\w.])(-?\d+(?:\.\d+)?)\s+([A-Za-zµμ°%][A-Za-z0-9/²³°µμ%_-]{0,12})(?=\W|$)')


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
    alternatives = [SYNONYMS[word] for word in meaningful if word in SYNONYMS]
    morphology = [variant for word in meaningful for variant in variants(word) if variant != word]
    return list(dict.fromkeys([*meaningful, *alternatives, *morphology]))[:16]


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


def retrieve(config, question):
    from knowledge import search
    meaningful = terms(question)
    if not meaningful:
        return [], [], []
    query = expanded(meaningful)
    paths = dict.fromkeys(path for path in (config.get('index','knowledge.db'), config.get('studio_index')) if path)
    rows, seen = [], set()
    for path in paths:
        # The strict query protects multi-term relevance against a repeated common
        # word; the expanded query still permits synonyms and partial matches.
        candidates = []
        if len(meaningful) > 1 or query != meaningful:
            candidates = search(path, ' '.join(meaningful), limit=12, all_terms=True, semantic=False)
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
    # Preserve index/FTS order for ties; never treat a semantic suggestion as an
    # exact match or let an irrelevant excerpt push out a matching one.
    ranked = sorted(rows, key=rank, reverse=True)
    return ranked[:5], meaningful, query


def _subject(value):
    words_in_subject = words(value)
    while words_in_subject and words_in_subject[0] in ('a','an','the','its','our','their','reported','measured','current'):
        words_in_subject.pop(0)
    return ' '.join(words_in_subject[-4:])


def disagreements(hits):
    observations = {}
    for index, (source, body) in enumerate(hits, 1):
        for clause in re.split(r'[!?;]+|\.(?=\s|$)|\n+', body):
            # Keep the nearest words before the relation, not preceding sentences.
            for match in re.finditer(r'(?i)\b([A-Za-z][A-Za-z0-9 _-]{0,70}?)\s+(?:is|was|equals?)\s+', clause):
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
