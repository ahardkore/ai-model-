"""Reproducible v0.2 curriculum. Never train on the original validation records."""
import argparse
import json
from pathlib import Path
import random
from foundation import FACTS, CAPITALS, pair, split


EXTRA = {
    'an ampere':'A unit of current.', 'an ohm':'A unit of resistance.',
    'a watt':'A unit of power.', 'a volt':'A unit of potential difference.',
    'a switch':'It opens or closes a circuit.', 'a sensor':'It measures a physical property.',
    'a transistor':'It switches or amplifies signals.', 'a fuse':'It breaks a circuit on excess current.',
    'a relay':'An electrically controlled switch.', 'an input pin':'It reads a signal.',
    'an output pin':'It drives a signal.', 'a GPIO pin':'A programmable input or output pin.',
    'a multimeter':'It measures electrical quantities.', 'a thermistor':'A temperature-sensitive resistor.',
    'a motor':'It converts energy into motion.', 'a battery':'It stores chemical energy.',
    'Linux':'An operating system kernel.', 'a process':'A running program.',
    'a file':'A named collection of data.', 'a directory':'A folder for files.',
    'a shell':'A command interpreter.', 'a string':'A sequence of characters.',
    'a boolean':'True or false.', 'an integer':'A whole number.',
    'a pixel':'One element of an image.', 'a router':'It forwards network packets.',
    'an algorithm':'A sequence of steps.', 'a bytecode interpreter':'It executes bytecode.',
    'a compiler':'It translates source code.', 'a kernel':'The core of an operating system.',
}
COMMANDS = {'list files':'ls','print the working directory':'pwd','show disk usage':'df -h',
            'show memory usage':'free -h','show uptime':'uptime','display the date':'date',
            'show running processes':'ps aux','list USB devices':'lsusb','show the hostname':'hostname',
            'identify the current user':'whoami','show kernel information':'uname -a',
            'list block devices':'lsblk','show CPU details':'lscpu','clear the terminal':'clear'}


def turns(name):
    return {'messages':[{'role':'user','content':f'Call me {name}.'},
                        {'role':'assistant','content':'Got it.'},
                        {'role':'user','content':'Tell me my name.'},
                        {'role':'assistant','content':name}]}


def prompt_key(row):
    return tuple(m['content'] for m in row['messages'] if m['role']=='user') if 'messages' in row else (row['user'],)


def curriculum():
    old,holdout=split()
    topics={}
    def add(topic,q,a):
        topics.setdefault(topic,[]).append(pair(q,a))
    for term,answer in {**FACTS,**EXTRA}.items():
        for template in ('Define {}.', 'Briefly explain {}.', 'What is {}?', 'Tell me about {}.',
                         'Explain {}.', 'Can you define {}?', 'Describe {} in one sentence.'):
            add('definitions',template.format(term),answer)
    for intent,cmd in COMMANDS.items():
        for template in ('Linux: {}','Which command will {}?', 'Command to {}?', 'How do I {} on Linux?'):
            add('linux',template.format(intent),cmd)
    for name in ('a','b','x','y','items','names','rows','data','text','words'):
        for function in ('len','print','type','sorted','list','str'):
            add('python',f'Python: call {function} on {name}',f'{function}({name})')
    for country,city in CAPITALS.items():
        for template in ('What city is the capital of {}?', 'Capital city of {}?', '{} has what capital?'):
            add('geography',template.format(country),city)
    for a in range(10):
        for b in range(10):
            for op,word,value in [('+','plus',a+b),('-','minus',a-b),('*','times',a*b)]:
                add('arithmetic',f'{a} {op} {b} =',value)
                add('arithmetic',f'Calculate {a} {word} {b}.',value)
    for n in range(1,26):
        for step in (1,2,3):
            add('sequence',f'Next: {n}, {n+step}, {n+2*step},',n+3*step)
    words='ant ark ash axe bag bat bay bee bin box bus cap cow cup day dot egg fan fox fog gas gem hat hen ink jet key kit lab lid log map net oak owl pan pen pie pod pot red sea sky sun tag tea toy van web win zip'.split()
    for word in words:
        for template,output in [('Repeat {}',word),('Echo: {}',word),('Uppercase {}',word.upper()),('Reverse {}',word[::-1])]:
            add('text',template.format(word),output)
    topics['dialogue']=[turns(n) for n in 'Amy Ava Ana Eve Ian Jim Joy Kim Lee Leo Lou Max May Meg Mia Pam Pat Ray Rob Sam Sue Tom Zoe'.split()]
    for q,a in [('Hi there','Hi!'),('Hello Grove','Hello!'),('How are you?','Ready to help.'),('What is your name?','Grove.'),('Good evening','Good evening!'),('Thanks','You are welcome.'),('Good night','Good night!')]:
        add('greeting',q,a)
    rng=random.Random(42)
    seen={prompt_key(r) for r in old+holdout}
    validation=[]
    train=old.copy()
    for rows in topics.values():
        rng.shuffle(rows)
        available=[]
        for row in rows:
            key=prompt_key(row)
            if key not in seen:
                available.append(row)
                seen.add(key)
        n=max(1,len(available)//10)
        validation.extend(available[:n])
        train.extend(available[n:])
    rng.shuffle(train)
    return train,validation


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    for name,rows in zip(('train','validation'),curriculum(), strict=False):
        (args.output/(name+'.jsonl')).write_text(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in rows),encoding='utf8')
        print(name,len(rows))
