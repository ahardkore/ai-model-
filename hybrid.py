"""Route explicit calculation and text requests, and budget grounded prompts."""
import re


def direct(phrase,numbers):
    for pattern,tool in ((r'(?:repeat|echo|copy)\s*:?\s+(.+)','echo'),
                         (r'(?:uppercase|upper case)\s*:?\s+(.+)','upper'),
                         (r'(?:lowercase|lower case)\s*:?\s+(.+)','lower'),
                         (r'(?:reverse|spell backwards)\s*:?\s+(.+)','reverse')):
        m=re.fullmatch(pattern,phrase,re.I)
        if m:
            return '/'+tool+' '+m[1]
    expr = re.sub(r'[?.,;]?\s*(?:reply|answer|respond)(?: with| in)? (?:digits|numbers|numerals) only$', '', phrase.casefold())
    prefixed = re.match(r"(?:what is|how much is|calculate|compute|what's|evaluate|solve)\s+",expr)
    if prefixed:
        expr=expr[prefixed.end():]
    expr=expr.rstrip(' =?').replace('×','*').replace('÷','/').replace('−','-')
    for word,symbol in [('multiplied by','*'),('divided by','/'),('times','*'),('plus','+'),('minus','-'),('over','/')]:
        expr=re.sub(r'\b'+word+r'\b',symbol,expr)
    expr=re.sub(r'\b[a-z]+\b',lambda m:str(numbers.get(m[0],m[0])),expr)
    if re.fullmatch(r'[\d. +*/%()\-]+',expr) and re.search(r'\d',expr):
        if prefixed or re.search(r'[\d)]\s*[+*/%\-]',expr):
            return '/calc '+expr


def evidence(hits,question,limit=320):
    """Prefer covered content words, then direct wording and shorter sentences."""
    from evidence_retrieval import matches, terms as evidence_terms
    terms=set(re.findall(r'\w+',question.casefold()))-set('a the how is it in what does where why are on of to for i my'.split())
    meaningful=evidence_terms(question) if question and len(question)<=2000 else []
    ranked=[]
    for source,body in hits:
        for sentence in re.split(r'(?<=[.!?])\s+|\n+',body):
            if sentence.strip():
                overlap=terms.intersection(re.findall(r'\w+',sentence.casefold()))
                matched=matches(meaningful,sentence)[0]
                ranked.append((-len(matched),-len(overlap),len(sentence),source,sentence))
    ranked.sort()
    if meaningful and any(-row[0]==len(meaningful) for row in ranked):
        ranked=[row for row in ranked if -row[0]==len(meaningful)]
    lines=[]
    for _,_,_,source,sentence in ranked:
        item=f'[{source}] {sentence[:limit]}'
        if item not in lines:
            lines.append(item)
        if len(lines)==2:
            break
    return '\n'.join(lines)
