"""Synthetic task families; fixed release subset and independent paraphrase probes."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
from curriculum import EXTRA, COMMANDS, curriculum, prompt_key
from foundation import FACTS, CAPITALS, pair, split

SERVICE = {
    'Pi shows a low voltage warning':'Check the power supply and cable.',
    'Pi reports thermal throttling':'Check airflow and cooling.',
    'Pi has no display':'Check the HDMI cable and display input.',
    'GPIO input floats':'Use a pull-up or pull-down resistor.',
    'I2C device is missing':'Check the bus, address and wiring.',
    'SD card is full':'Check disk usage with df -h.',
    'Microphone is silent':'Check capture levels in alsamixer.',
    'USB device is missing':'Check lsusb and the cable.',
    'Wi-Fi is disconnected':'Check the network name and signal.',
    'Pi clock is wrong':'Check time synchronization.',
}
CITIES = {**CAPITALS,'Norway':'Oslo','Portugal':'Lisbon','Greece':'Athens','Austria':'Vienna',
          'Denmark':'Copenhagen','Sweden':'Stockholm','Finland':'Helsinki','Chile':'Santiago',
          'Poland':'Warsaw','Hungary':'Budapest','Ireland':'Dublin','Belgium':'Brussels'}


def families():
    for item,reply in {**FACTS,**EXTRA}.items():
        for q in ('In simple terms, what is {}?', 'What does {} mean?', 'Short definition of {}?',
                  'I need a definition of {}.', 'Describe {}.', 'Explain {} briefly.'):
            yield 'definitions',pair(q.format(item),reply)
    for issue,reply in SERVICE.items():
        for q in ('{}.', 'Help: {}.', 'Troubleshoot: {}.', '{}. What should I check?',
                  'First check: {}?', 'How do I fix this: {}?', 'Diagnosis: {}.', '{}. Any tips?'):
            yield 'pi',pair(q.format(issue),reply)
    for operation,cmd in COMMANDS.items():
        for q in ('Linux command to {}?', 'On Linux, {}.', 'Shell: {}', 'How can I {}?', 'Tool to {}?'):
            yield 'linux',pair(q.format(operation),cmd)
    for country,city in CITIES.items():
        for q in ('Capital of {}?', 'What is the capital city of {}?', 'Name the capital of {}.',
                  'Which city is the capital of {}?', 'What city is the capital of {}?'):
            yield 'geography',pair(q.format(country),city)
    for n in range(100):
        for m in range(50):
            for op,total in [('+',n+m),('-',n-m),('*',n*m)]:
                yield 'arithmetic',pair(f'{n} {op} {m} =',total)
    for n in range(1000):
        for op,ans in [('double',2*n),('square',n*n),('increment',n+1)]:
            yield 'arithmetic',pair(f'{op} {n}',ans)
        yield 'python',pair(f'Python: print {n}',f'print({n})')
        yield 'python',pair(f'Python: loop from zero to {n} exclusive',f'range({n})')
        yield 'reading',pair(f'The sensor reports {n} mV. How many mV?',n)
        yield 'reading',pair(f'Log: fan speed {n} RPM. Give the speed.',n)
        yield 'dialogue',{'messages':[{'role':'user','content':f'Keep code {n}.'},
            {'role':'assistant','content':'Noted.'},{'role':'user','content':'Which code?'},
            {'role':'assistant','content':str(n)}]}


def generate(full=False):
    previous, old_val=curriculum()
    blocked={prompt_key(row) for row in previous+old_val+split()[1]}
    rng=random.Random(303)
    bins={}
    for topic,row in families():
        key=prompt_key(row)
        if key in blocked:
            continue
        blocked.add(key)
        bins.setdefault(topic,[]).append(row)
    train=[dict(row,source='grove-v0.2') for row in previous]
    valid=[]
    caps={'arithmetic':260,'python':120,'reading':180,'dialogue':100}
    for topic,rows in bins.items():
        rng.shuffle(rows)
        n=min(24,max(4,len(rows)//10))
        for i,row in enumerate(rows):
            if not full and i>=n+caps.get(topic,len(rows)):
                continue
            (valid if i<n else train).append(dict(row,source='grove-v0.3:'+topic))
    rng.shuffle(train)
    return train,valid


def probes():
    for term,answer in {**FACTS,**EXTRA}.items():
        yield dict(category='definition',prompt=f'In brief, describe {term}.',accept=[answer])
    for issue,answer in SERVICE.items():
        yield dict(category='pi',prompt=f'{issue}. How can I troubleshoot it?',accept=[answer])
    for operation,cmd in COMMANDS.items():
        yield dict(category='linux',prompt=f'Which Linux command can {operation}?',accept=[cmd])
    for country,city in CITIES.items():
        yield dict(category='geography',prompt=f'Give the capital city for {country}.',accept=[city])
    for n in range(10):
        yield dict(category='reading',prompt=f'Meter reading: {n} mV. Return the reading in mV.',accept=[str(n)])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--full',action='store_true')
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    train,valid=generate(args.full)
    for name,rows in [('train',train),('validation',valid),('probes',list(probes()))]:
        (args.output/(name+'.jsonl')).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf8')
        print(name,len(rows),Counter(r.get('source',r.get('category')) for r in rows))
