"""Fixed synthetic diagnostic. No training or assistant imports."""
import json
from pathlib import Path


def cases():
    rows=[]
    def add(category,prompt,answer,*aliases,history=None):
        row=dict(category=category,prompt=prompt,accept=list(map(str,(answer,*aliases))))
        if history:
            row['history']=history
        rows.append(row)
    for item in ('France:Paris:FR Germany:Berlin:DE Italy:Rome:IT Spain:Madrid:ES Portugal:Lisbon:PT '
                 'Austria:Vienna:AT Ireland:Dublin:IE Denmark:Copenhagen:DK Finland:Helsinki:FI Norway:Oslo:NO '
                 'Sweden:Stockholm:SE Poland:Warsaw:PL Greece:Athens:GR Hungary:Budapest:HU Japan:Tokyo:JP '
                 'China:Beijing:CN Thailand:Bangkok:TH Vietnam:Hanoi:VN Nepal:Kathmandu:NP India:New_Delhi:IN '
                 'Canada:Ottawa:CA Mexico:Mexico_City:MX Brazil:Brasilia:BR Peru:Lima:PE Argentina:Buenos_Aires:AR '
                 'Colombia:Bogota:CO Chile:Santiago:CL Uruguay:Montevideo:UY Paraguay:Asuncion:PY Ecuador:Quito:EC '
                 'Egypt:Cairo:EG Kenya:Nairobi:KE Uganda:Kampala:UG Morocco:Rabat:MA Algeria:Algiers:DZ '
                 'Ghana:Accra:GH Senegal:Dakar:SN Nigeria:Abuja:NG Australia:Canberra:AU Iceland:Reykjavik:IS '
                 'Belgium:Brussels:BE Bulgaria:Sofia:BG Romania:Bucharest:RO Serbia:Belgrade:RS Croatia:Zagreb:HR '
                 'Latvia:Riga:LV Estonia:Tallinn:EE Lithuania:Vilnius:LT Ukraine:Kyiv:UA Pakistan:Islamabad:PK').split():
        country,city,code=item.replace('_',' ').split(':')
        add('knowledge',f'Name the capital city of {country}.',city)
        add('knowledge',f'Which country has {city} as its capital?',country)
        add('knowledge',f'ISO alpha-2 code for {country}?',code)
    for i in range(100):
        a,b=i+13,3+i%9
        word='Pine'+str(a)
        q,r=[(f'Reverse {word}',word[::-1]),(f'Repeat {word}',word),(f'Uppercase {word}',word.upper()),
             (f'Lowercase {word}',word.lower()),(f'Write {word} twice, separated by a space.',word+' '+word)][i%5]
        add('instructions',q,r)
        q,r=[(f'{a} * {b} + 11',a*b+11),(f'What is {a} minus {b}?',a-b),
             (f'{b} boxes contain {a} bulbs each. How many bulbs in total?',a*b),
             (f'Solve {b}x + 2 = {a*b+2}',a)][i%4]
        add('math',q,r)
        q,r=[(f'Is {a} greater than {b*b}?','yes' if a>b*b else 'no'),
             (f'What comes next: {a}, {a+b}, {a+2*b}, {a+3*b}?',a+4*b),
             (f'All group {a} members wear red. Jo belongs to group {a}. What color does Jo wear?','red'),
             (f'Is {a} divisible by {b}?','yes' if a%b==0 else 'no')][i%4]
        add('logic',q,r)
        add('reading',f'Log: pump A ran for {a} minutes. Pump B ran for {b} minutes. How long did pump {"AB"[i%2]} run?',f'{(a,b)[i%2]} minutes')
        q,r=[(f'{b} identical {a} V batteries in series. Total voltage?',a*b),
             (f'Current is {b} A and resistance is {a} ohms. Find voltage.',a*b),
             (f'{a} V at {b} A. What is the power?',a*b),
             (f'{a} ohms and {b} ohms in series. Total resistance?',a+b)][i%4]
        add('electronics',q,f'{r} '+('V','V','W','ohms')[i%4])
        q,r=[(f'Python: what does len("{word}") return?',len(word)),(f'Python: print the integer {a}.',f'print({a})'),
             (f'Python: evaluate {a} // {b}',a//b),(f'Python: evaluate {a} % {b}',a%b)][i%4]
        add('programming',q,r)
        q,r=[('measure CPU temperature','vcgencmd measure_temp'),('list USB devices','lsusb'),('show memory usage','free -h'),('show uptime','uptime'),('list block devices','lsblk'),('show CPU details','lscpu'),('show the hostname','hostname'),('show kernel information','uname -a'),('show running processes','ps aux'),('show disk usage','df -h')][i%10]
        board=['Pi 3','Pi 4','Pi 5','Pi Zero 2 W','Pi 400'][i//20]
        add('pi',f'{board}: '+('which command can ' if i%20<10 else 'give a shell command to ')+q+'?',r)
        q,r=[('I see undervoltage','power supply'),('CPU is overheating','cooling'),('monitor says no signal','HDMI'),('input pin reads random values','pull-up'),('I2C sensor not detected','wiring'),('no disk space left','disk usage'),('mic records silence','capture levels'),('USB peripheral missing','lsusb'),('wireless link down','network name'),('system time is incorrect','time synchronization')][i%10]
        add('troubleshooting',f'{board}: {q}. '+('What should I check first?' if i%20<10 else 'How can I diagnose this?'),r)
        if i<50:
            add('memory',f'What is the label for rack {a}?',word,history=[[f'Rack {a} is labeled {word}.','OK.'],[f'Rack {b} is labeled Oak.','OK.']])
    assert len(rows)==len({r['prompt'] for r in rows})==1000
    return rows

if __name__=='__main__':
    Path('benchmark1000.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in cases()))
