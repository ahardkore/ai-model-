import json, random, sys
from pathlib import Path
from curriculum_v3 import generate
from foundation import pair


def dataset():
    train,val=generate()
    rng=random.Random(404)
    for n in range(150):
        x=str(n)
        for prompt,answer in [(f'Log: motor speed is {x} rpm. Read speed.',x+' rpm'),
                              (f'Reading: {x} volts. Extract voltage.',x+' V'),
                              (f'Python: output {x}',f'print({x})'),
                              (f'Is {x} even?',('no' if n%2 else 'yes')),
                              (f'Copy code R{x}',f'R{x}')]:
            (val if n%17==0 else train).append(pair(prompt,answer))
    rng.shuffle(train)
    return train,val

if __name__=='__main__':
    folder=Path(sys.argv[1]); folder.mkdir(parents=True)
    for name,rows in zip(('train','validation'),dataset()):
        print(name,len(rows))
        (folder/(name+'.jsonl')).write_text(''.join(json.dumps(r)+'\n' for r in rows))
