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
    """Prefer the shortest sentence with the most matching content words."""
    terms=set(re.findall(r'\w+',question.casefold()))-set('a the how is it in what does where why are on of to for i my'.split())
    ranked=[]
    for source,body in hits:
        for sentence in re.split(r'(?<=[.!?])\s+|\n+',body):
            if sentence.strip():
                overlap=terms.intersection(re.findall(r'\w+',sentence.casefold()))
                ranked.append((-len(overlap),len(sentence),source,sentence))
    lines=[]
    for _,_,source,sentence in sorted(ranked):
        item=f'[{source}] {sentence[:limit]}'
        if item not in lines:
            lines.append(item)
        if len(lines)==2:
            break
    return '\n'.join(lines)
