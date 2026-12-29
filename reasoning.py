"""Small offline handlers. No execution of user expressions or shell commands."""
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata
from curriculum import COMMANDS


def plain(s):
    return ''.join(c for c in unicodedata.normalize('NFD',s.casefold()) if not unicodedata.combining(c))


@lru_cache(maxsize=1)
def geography():
    countries=json.loads(Path(__file__).with_name('countries.json').read_text(encoding='utf8'))
    return ({plain(country):(city,code) for code,(country,city) in countries.items()},
            {plain(city):country for country,city in countries.values()})


def facts(q):
    if 'capital' not in q and 'iso' not in q:
        return
    by_name,by_city=geography()
    if m:=re.fullmatch(r'(?:what is |what\'s |name |give |tell me )?(?:the )?capital(?: city)? (?:of|for) (.+)',q):
        return by_name.get(plain(m[1]),(None,None))[0]
    if m:=re.fullmatch(r'(?:which|what) country has (.+) as its capital',q):
        return by_city.get(plain(m[1]))
    if m:=re.fullmatch(r'(?:iso )?(?:alpha-2|two-letter country) code (?:of|for) (.+)',q):
        return by_name.get(plain(m[1]),(None,None))[1]


def reading(text,recent):
    # Match an entity in the question to a separate statement, not the first number.
    if m:=re.search(r'how long did (.+?) (?:run|last|operate|work)$',text,re.I):
        found=re.findall(r'\b'+re.escape(m[1])+r' (?:ran|lasted|operated|worked) for (\d+(?:\.\d+)? (?:seconds?|minutes?|hours?|days?))\b',text[:m.start()],re.I)
        if len(set(found))==1:
            return 'Reading',found[0]
    if m:=re.search(r'(?:how many|return the reading in|read(?:ing)? in) (mV|V|A|mA|rpm|watts?|volts?|amps?)$',text,re.I):
        values=re.findall(r'(-?\d+(?:\.\d+)?)\s*'+re.escape(m[1])+r'\b',text[:m.start()],re.I)
        if len(set(values))==1:
            return 'Reading',values[0]
    if m:=re.fullmatch(r'(?:what is the label for|what did i label) (.+)',text,re.I):
        for user,_ in recent:
            hit=re.fullmatch(re.escape(m[1])+r' (?:is |was )?label(?:l)?ed (.+)',user.rstrip('.'),re.I)
            if hit:
                return 'Memory',hit[1]


def calculate(q):
    if m:=re.fullmatch(r'(?:solve )?(-?\d+)\s*\*?x\s*([+-])\s*(\d+)\s*=\s*(-?\d+)',q):
        if int(m[1]):
            from fractions import Fraction
            return str(Fraction(int(m[4])+(-1 if m[2]=='+' else 1)*int(m[3]),int(m[1])))
    if m:=re.fullmatch(r'is (-?\d+) (greater than|less than|divisible by) (-?\d+)',q):
        a,b=int(m[1]),int(m[3])
        if m[2]=='divisible by' and not b:
            return
        ok=a>b if m[2]=='greater than' else a<b if m[2]=='less than' else a%b==0
        return 'yes' if ok else 'no'
    if m:=re.fullmatch(r'(?:what comes next|next):\s*(-?\d+(?:,\s*-?\d+){2,})',q):
        seq=list(map(int,m[1].split(',')))
        diffs={b-a for a,b in zip(seq,seq[1:], strict=False)}
        if len(diffs)==1:
            return str(seq[-1]+diffs.pop())
    if m:=re.fullmatch(r'(\d+) (?:boxes|bags|packs|cases) (?:contain|have|hold) (\d+) (\w+) each\. how many \3 (?:in total|altogether)',q):
        return str(int(m[1])*int(m[2]))
    number=r'(\d+(?:\.\d+)?)'
    for pattern,unit,add in [
        (number+r' (?:identical )?'+number+r'\s*(?:v|volt) (?:batteries|cells) in series[.,] (?:total voltage|what is the total voltage)','V',False),
        (r'current is '+number+r'\s*a and resistance is '+number+r' ohms[.,] (?:find|calculate) voltage','V',False),
        (number+r'\s*v at '+number+r'\s*a[.,] (?:what is the |find |calculate )power','W',False),
        (number+r' ohms and '+number+r' ohms in series[.,] total resistance','ohms',True)]:
        if m:=re.fullmatch(pattern,q):
            from decimal import Decimal
            a,b=map(Decimal,m.groups())
            return f'{a+b if add else a*b:f} {unit}'


def programming(text):
    if m:=re.fullmatch(r'python:\s*(?:what does )?len\((["\'])([^"\'\\]*)\1\)(?: return)?',text,re.I):
        return str(len(m[2]))
    if m:=re.fullmatch(r'python: print (?:the integer )?(-?\d+)',text,re.I):
        return f'print({int(m[1])})'
    if m:=re.fullmatch(r'python: evaluate (-?\d+) (//|%) (-?\d+)',text,re.I):
        a,b=int(m[1]),int(m[3])
        if b:
            return str(a//b if m[2]=='//' else a%b)


CHECKS=[('undervoltage|low voltage','Check the power supply and cable.'),
        ('overheat|thermal throttling','Check airflow and cooling.'),
        ('no signal|no display','Check the HDMI cable and monitor input.'),
        ('input pin reads random|floating input','Check the pull-up or pull-down resistor.'),
        ('i2c.*(?:not detected|missing)','Check wiring and the I2C address.'),
        ('no disk space|disk full','Check disk usage with df -h.'),
        ('mic.*silence','Check capture levels in alsamixer.'),
        ('usb.*missing','Check lsusb and the device cable.'),
        ('wireless link down|wi-fi disconnected','Check the network name and signal.'),
        ('time is incorrect|clock is wrong','Check time synchronization.')]


def resolve(text,recent):
    if text.startswith('/') or len(text)>1500:
        return
    text=text.rstrip('?.!')
    q=text.casefold()
    if result:=reading(text,recent):
        return result
    for name,fn,arg in [('GeoNames',facts,q),('Reasoning',calculate,q),('Python',programming,text)]:
        if answer:=fn(arg):
            return name,answer
    if m:=re.fullmatch(r'(?:(?:raspberry )?pi [\w ]+: )?(?:which (?:linux )?command can |give a shell command to |linux command to )(.+)',q):
        for task,cmd in {**COMMANDS,'measure CPU temperature':'vcgencmd measure_temp'}.items():
            if task.casefold()==m[1]:
                return 'Command reference',cmd
    if re.search(r'\b(?:pi|gpio|i2c)\b',q) and re.search('check|diagnose|troubleshoot',q):
        for pattern,reply in CHECKS:
            if re.search(pattern,q):
                return 'Diagnostic suggestion',reply
