"""Generate Grove's small, original teaching corpus. No network or evaluation inputs."""
import argparse
import json
from pathlib import Path
import random

FACTS = {
    'RAM':'Working memory.', 'GPIO':'General purpose input and output.',
    'a resistor':'It limits current.', 'a capacitor':'It stores charge.',
    'a diode':'It conducts mainly in one direction.', 'a voltmeter':'It measures voltage.',
    'a heat sink':'It transfers heat.', 'a fan':'It moves air.',
    'an LED':'A light emitting diode.', 'a byte':'Eight bits.',
    'a Raspberry Pi':'A single-board computer.', 'a CPU':'A processor.',
    'Python':'A programming language.', 'a loop':'It repeats code.',
    'a function':'A reusable block of code.', 'a list':'An ordered collection.',
    'a dictionary':'A collection of key-value pairs.', 'a bit':'A binary digit.',
    'a variable':'A name for a value.', 'an SSD':'Solid state storage.',
}
CAPITALS = {'Japan':'Tokyo','Italy':'Rome','Canada':'Ottawa','Spain':'Madrid',
            'Germany':'Berlin','Egypt':'Cairo','Kenya':'Nairobi','Peru':'Lima'}


def pair(q,a):
    return {'user':q,'assistant':str(a)}


def examples():
    rows=[]
    for term,answer in FACTS.items():
        for template in ('What is {}?', 'Explain {}.', 'Tell me about {}.'):
            rows.append(pair(template.format(term),answer))
    for country,city in CAPITALS.items():
        rows.extend([pair(f'Capital of {country}?',city),pair(f'Name the capital of {country}.',city)])
    for a in range(10):
        for b in range(10):
            rows.append(pair(f'{a} + {b} =',a+b))
            rows.append(pair(f'{a} - {b} =',a-b))
    for word in 'red blue gold violet cloud sun day sky cat dog pi bird chip pin wire lamp beam moon tree wave star'.split():
        rows.extend([pair(f'Repeat {word}',word),pair(f'Uppercase {word}',word.upper()),pair(f'Reverse {word}',word[::-1])])
    for name in 'Alex Sam May Zoe Tim Lee Kim Leo Eve Jay Mia Max Ann Amy Ada Eli Bob Jan Pat Ray'.split():
        rows.append({'messages':[{'role':'user','content':f'My name is {name}.'},
                                 {'role':'assistant','content':f'Hi {name}.'},
                                 {'role':'user','content':'Who am I?'},
                                 {'role':'assistant','content':name}]})
    for q,a in [('Hello','Hello!'),('Hi','Hi!'),('Good morning','Good morning!'),('Thank you','You are welcome.'),
                ('Hola','¡Hola!'),('Bonjour','Bonjour !'),('Who are you?','I am Grove.'),('Bye','Goodbye!')]:
        rows.append(pair(q,a))
    rows.extend([pair('Python: print 7','print(7)'),pair('Python: length of x','len(x)'),
                 pair('Linux: list files','ls'),pair('Linux: current directory','pwd'),
                 pair('Pi GPIO logic voltage?','3.3 V'),pair('Pi GPIO numbering library?','gpiozero')])
    return rows


def split(seed=42):
    rows=examples()
    random.Random(seed).shuffle(rows)
    return rows[32:], rows[:32]


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    for name,rows in zip(('train','validation'),split(), strict=False):
        with (args.output/(name+'.jsonl')).open('x',encoding='utf8') as f:
            for row in rows:
                print(json.dumps(row,ensure_ascii=False),file=f)
        print(name,len(rows))
