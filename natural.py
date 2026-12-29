"""Map common spoken requests to the existing local tool protocol."""
from datetime import datetime, timedelta
import re
from pi_ai import classify
from hybrid import direct

READ = {
    'tasks': ['what are my tasks', 'show my tasks', 'what do i need to finish today', 'list tasks'],
    'agenda': ['show my reminders', 'what is on my agenda', 'list reminders'],
    'device': ['how much memory do you have available', 'show device information', 'check system status'],
    'activity': ['show recent activity', 'show tool history'],
    'tools': ['what can you do', 'list tools'],
}
NUMBERS = dict(zip('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split(),range(21), strict=False))
FOLLOW = 'When should I remind you?'


def when(phrase, now):
    phrase = phrase.strip().lower()
    m = re.fullmatch(r'in (\w+) (minutes?|hours?|days?)', phrase)
    if m:
        amount, unit = m.groups()
        amount = NUMBERS.get(amount,amount)
        if not str(amount).isdigit():
            return None
        return now + timedelta(**{unit.rstrip('s')+'s':int(amount)})
    m = re.fullmatch(r'(?:(today|tomorrow) )?(?:at )?(noon|midnight|\w+(?::\d\d)?)(?: *(am|pm))?',phrase)
    if not m:
        return None
    day, clock, suffix = m.groups()
    if clock.endswith(('am','pm')):
        suffix, clock = clock[-2:], clock[:-2]
    h, _, minute = clock.partition(':')
    h = {'noon':12,'midnight':0,**NUMBERS}.get(h,h)
    if not str(h).isdigit():
        return None
    hour = int(h)
    if suffix:
        if not 1 <= hour <= 12:
            return None
        hour = hour%12 + (12 if suffix=='pm' else 0)
    if hour>23 or int(minute or 0)>59:
        return None
    result = now.replace(hour=hour,minute=int(minute or 0),second=0,microsecond=0)
    return result+timedelta(days=int(day=='tomorrow' or (not day and result<=now)))


def parse(text, config, now):
    phrase = re.sub(r'^please\s+', '', text.strip().rstrip('?.!'), flags=re.I)
    key = phrase.casefold()
    aliases = config.get('aliases',{})
    if key in aliases:
        return aliases[key]
    command = direct(phrase,NUMBERS)
    if command:
        return command
    m = re.fullmatch(r'remember (?:that )?(.+?) (is|uses|=) (.+)',phrase,re.I)
    if m:
        return f'/note {m[1]} = {m[3]}'
    m = re.fullmatch(r'(?:read (?:my )?note(?: about)?|what is|what does) (.+?)(?: use)?',phrase,re.I)
    if m and (key.startswith('read ') or m[1].lower().startswith('my ')) and key not in READ['agenda']:
        return '/read '+m[1]
    m = re.fullmatch(r'(?:add (?:a )?task|make a plan to|plan to) (.+)',phrase,re.I)
    if m:
        return '/plan '+re.sub(r'\s+(?:and )?then\s+', ' | ',m[1],flags=re.I)
    m = re.fullmatch(r'(?:finish|complete|mark) task (\w+)(?: (?:as )?done)?',key)
    if m and (m[1].isdigit() or m[1] in NUMBERS):
        return '/done '+str(NUMBERS.get(m[1],m[1]))
    m = re.fullmatch(r'remind me (.+?) to (.+)',phrase,re.I)
    if m:
        due = when(m[1],now)
        if due:
            return f'/remind {due:%Y-%m-%d %H:%M} {m[2]}'
    examples = {name:phrases+config.get('intent_examples',{}).get(name,[]) for name,phrases in READ.items()}
    result = classify(key,examples)
    if result['similarity']>=.82:
        return '/'+result['intent']


def route(text, recent, config, now=None):
    now = now or datetime.now()
    if text.startswith('/'):
        return [text], None
    if recent and recent[0][1]==FOLLOW:
        due = when(text.rstrip('.!?'),now)
        if due:
            return [f'/remind {due:%Y-%m-%d %H:%M} {recent[0][0][13:]}'], None
    if text.lower().startswith('remind me to '):
        message = text[13:].rstrip('.!?')
        for m in re.finditer(r' (?:tomorrow|today|at|in) ',message,re.I):
            due = when(message[m.start():],now)
            if due:
                return [f'/remind {due:%Y-%m-%d %H:%M} {message[:m.start()]}'], None
        return [], FOLLOW
    parts = re.split(r'\s+and (?:also )?(?=show |list |calculate |what |check )',text,flags=re.I)
    commands = [parse(part, config, now) for part in parts]
    return (commands,None) if all(commands) else ([],None)
