"""Generate matched counterfactual readings, replay questions and book paraphrases."""
import json
from pathlib import Path
import random
import re


FORMS={
    'labels':('A has tag {}. B has tag {}.',('What tag does {} have?', 'Tag of {}?', 'Which tag belongs to {}?', 'Give the tag for {}.')),
    'colors':('A is {}. B is {}.',('What color is {}?', 'Color of {}?', 'Which color is {}?', 'Give the color for {}.')),
    'years':('A opened in {}. B opened in {}.',('When did {} open?', 'Opening year of {}?', 'When was {} opened?', 'Give the year {} opened.')),
    'places':('A is in {}. B is in {}.',('Where is {}?', 'Location of {}?', 'Where is {} located?', 'Give the location of {}.')),
}


def options():
    countries=json.loads(Path(__file__).with_name('countries.json').read_text())
    cities=sorted({city for _,city in countries.values() if city.isascii() and city.isalpha() and len(city)<=5})
    return dict(labels=list('0123456789'),colors='red blue black green white pink gray gold'.split(),
                years=[str(i) for i in range(1990,2006)],places=cities[:20])


def passage(text,question):
    return f'{text.strip()} {question.strip()}'


def variants(q):
    for pattern,templates in [
        (r'Who built (.+)\?',('Who constructed {}?','Name the builder of {}.')),
        (r'Where is (.+)\?',('Where is {} located?','What is the location of {}?')),
        (r'When was (.+) built\?',('What year was {} built?','When was {} constructed?')),
        (r'What does (.+) use\?',('What is used by {}?',))]:
        if match:=re.fullmatch(pattern,q,re.I):
            return [t.format(match[1]) for t in templates]
    return []


def augment(row):
    evidence=row.get('evidence','')
    text=' '.join(evidence) if isinstance(evidence,list) else evidence
    yield row
    for question in [row['user'],*variants(row['user'])]:
        if question!=row['user']:
            yield dict(row,user=question)
        if text:
            yield dict(row,user=passage(text,question))


def splits():
    rng=random.Random(805)
    groups=[[],[],[]]
    for name,values in options().items():
        template,questions=FORMS[name]
        pairs=[(a,b) for a in values for b in values if a<b]
        rng.shuffle(pairs)
        for idx,(a,b) in enumerate(pairs[:28]):
            fold=2 if idx<4 else 1 if idx<8 else 0
            for first,second in ((a,b),(b,a)):
                text=template.format(first,second)
                for subject,answer in [('A',first),('B',second)]:
                    for form in (questions[:2] if fold==0 else [questions[fold+1]]):
                        groups[fold].append(dict(category=name,user=passage(text,form.format(subject)),assistant=answer,evidence=text))
    for group in groups:
        rng.shuffle(group)
    return groups
