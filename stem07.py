"""Explicit STEM commands plus narrow natural-language translations."""
import re
import subprocess
import sys
from pathlib import Path

NUMBER=r'([+-]?(?:\d+(?:\.\d*)?|\.\d+))'
HELP='''/math 3/4 + 1/6 · 15% of 80 · ratio 12,18 · decimal sqrt(2)
/math solve x^2-5x+6=0 · simplify · expand · factor · verify (x+1)^2=x^2+2x+1
/math derivative x^3 · integrate x^2,0,3 · limit sin(x)/x,0
/math sind(30) · sin(pi/2) · distance 0,0,3,4 · slope · midpoint · circle 3 · sphere 2 · triangle 3,4 · hypotenuse 3,4
/math root cos(x)-x,1 · system 2,1;1,-1|5,1
/math det 1,2;3,4 · inverse · rank · transpose · matmul 1,2|3;4 · dot · cross
/math stats 1,2,3 · mean · median · variance · stdev · choose 5,2 · binomial 5,2,1/2
/science for formulas · /science force 3 kg, 2 m/s^2 · /convert 72 km/h to m/s
/science molarity 0.5 mol, 2 L · /science solute 0.2 mol/L, 500 mL
/science solution_volume 0.1 mol, 0.2 mol/L · /science dilution 1 mol/L, 0.1 mol/L, 250 mL
/science wave_speed 440 Hz, 0.78 m · /science wave_length 343 m/s, 440 Hz · /science photon_energy 5e14 Hz
/science uncertainty multiply 2 +/- 0.1 m, 3 +/- 0.2 m
/science sample 1.1 m, 110 cm, 0.9 m · /science checkunit N -> kg*m/s^2
/science fit 0 s:1 m, 1 s:3 m, 2 s:5 m · /science weighted 10 +/- 1 cm, 12 +/- 2 cm
/science electronics help · LED sizing, resistor ratings, RC transients and filters
/science mechanical help · /science chemistry help · /science biology help · /science programming help'''


# Only explicit, fully labelled quantities route to these deterministic tools.
# This is intentionally not a general natural-language understanding system.
NATURAL_SCIENCE = {
    'force': ('force', {'mass':'mass', 'acceleration':'acceleration'}),
    'density': ('density', {'mass':'mass', 'volume':'volume'}),
    'voltage': ('voltage', {'current':'current', 'resistance':'resistance'}),
    'electrical power': ('power', {'voltage':'voltage', 'current':'current'}),
    'ideal gas pressure': ('gas', {'amount':'amount', 'temperature':'temperature', 'volume':'volume'}),
    'molarity': ('molarity', {'amount':'amount', 'solute amount':'amount', 'volume':'volume', 'solution volume':'volume'}),
    'solute amount': ('solute', {'concentration':'concentration', 'volume':'volume', 'solution volume':'volume'}),
    'solution volume': ('solution_volume', {'amount':'amount', 'solute amount':'amount', 'concentration':'concentration'}),
    'stock volume': ('dilution', {'stock concentration':'stock', 'target concentration':'target', 'final volume':'final_volume'}),
    'wave speed': ('wave_speed', {'frequency':'frequency', 'wavelength':'wavelength'}),
    'wave frequency': ('wave_frequency', {'speed':'speed', 'wave speed':'speed', 'wavelength':'wavelength'}),
    'wavelength': ('wave_length', {'speed':'speed', 'wave speed':'speed', 'frequency':'frequency'}),
    'photon energy': ('photon_energy', {'frequency':'frequency'}),
}
NATURAL_QUANTITY = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\s*[a-zA-ZµμΩ°%_]+(?:\^-?[1-9]|[²³])?(?:(?:[*/])[a-zA-ZµμΩ°%_]+(?:\^-?[1-9]|[²³])?)*'


def natural_science(text):
    """Translate only complete, explicitly labelled quantities and preserve unit case."""
    if not isinstance(text, str) or len(text) > 1000:
        return None
    text = text.strip().rstrip('?!').strip()
    if text.endswith('.'):
        text = text[:-1].rstrip()
    match = re.fullmatch(r"(?:please\s+)?(?:what is|what's|calculate|find)\s+(?:the\s+)?([a-z ]+?)\s+(?:if|when|with)\s+(.+)", text, re.I)
    if not match:
        return None
    entry = NATURAL_SCIENCE.get(match[1].casefold())
    if not entry:
        return None
    name, labels = entry
    parts = re.split(r'\s*,\s*(?:and\s+)?|\s+and\s+', match[2], flags=re.I)
    if not 1 <= len(parts) <= 3:
        return None
    values = {}
    for part in parts:
        item = re.fullmatch(r'\s*(?:the\s+)?([a-z ]+?)\s*(?:=|\bis\b|\bof\b)\s*('+NATURAL_QUANTITY+r')\s*', part, re.I)
        if not item:
            return None
        label = labels.get(item[1].strip().casefold())
        if not label or label in values:
            return None
        values[label] = item[2]
    # Source the field order from the same specification used by the calculator.
    from science07 import FORMULAS
    fields = [field.split(':')[0] for field in FORMULAS[name][0].split()]
    if set(values) != set(fields):
        return None
    return 'science', name+' '+', '.join(values[field] for field in fields)


def translate(text):
    text=text.strip()
    cmd,_,arg=text.partition(' ')
    if cmd.lower() in ('/math','/convert','/science','/word','/program','/school','/school71','/steps69','/program09','/word07'):
        return cmd[1:].lower(),arg
    if text.startswith('/'):
        return None
    if request := natural_science(text):
        return request
    q=re.sub(r'^(?:please )?(?:what is |calculate |find )?(?:the )?', '',text.rstrip('?!. '),flags=re.I)
    if m:=re.fullmatch(r'convert (.+?) (?:into|to) (.+)',q,re.I):
        return 'convert',m[1]+' to '+m[2]
    if m:=re.fullmatch(r'(?:molar mass of|molecular weight of) (.+)',q,re.I):
        return 'science','mass '+m[1]
    if m:=re.fullmatch(r'balance (.+(?:->|→).+)',q,re.I):
        return 'science','balance '+m[1]
    if m:=re.fullmatch(r'(?:differentiate|derivative of|integrate|integral of|factor|expand|simplify|solve) .+',q,re.I):
        q=re.sub(r'^derivative of ','derivative ',q,flags=re.I)
        q=re.sub(r'^integral of ','integrate ',q,flags=re.I)
        if '=' in q or re.fullmatch(r'[a-z]+ [x\d.\s+*/()^-]+',q,re.I) or re.search(r'\w+\(',q):
            return 'math',q
    if re.fullmatch(NUMBER+r'\s*%\s*of\s*'+NUMBER,q,re.I):
        return 'math',q
    if m:=re.fullmatch(r'(?:area of (?:a )?circle|volume of (?:a )?sphere) (?:with )?radius '+NUMBER,q,re.I):
        return 'math',('circle ' if 'circle' in q.lower() else 'sphere ')+m[1]
    if m:=re.fullmatch(r'(?:i have )?(one|two|three|four|five|six|seven|eight|nine|ten) batteries rated at (.+)',q,re.I):
        count='zero one two three four five six seven eight nine ten'.split().index(m[1].lower())
        q=f'{count} batteries rated at {m[2]}'
    if m:=re.fullmatch(r'(?:a |an )?\w+ (?:travels|covers|moves) '+NUMBER+r' (km|m|mi) in '+NUMBER+r' (hours?|minutes?|seconds?|h|s)\. (?:what is (?:its|the) |find (?:its|the) )(?:average )?speed',q,re.I):
        return 'science',f'speed {m[1]} {m[2]}, {m[3]} {m[4]}'
    if m:=re.fullmatch(r'force (?:on|for) (?:a )?'+NUMBER+r' (kg|g) (?:mass|object) accelerating at '+NUMBER+r' m/s(?:\^2|²)',q,re.I):
        return 'science',f'force {m[1]} {m[2]}, {m[3]} m/s^2'
    if m:=re.fullmatch(r'(?:i have )?'+NUMBER+r' (?:identical )?(?:batteries rated at )?'+NUMBER+r' (?:volts?|v)(?: batteries| each\. they are connected) in series[.,] (?:what is the )?total voltage',q,re.I):
        return 'convert',f'{float(m[1])*float(m[2])} V to V'
    if m:=re.fullmatch(r'(?:i have )?(\d+) (?:bags|packs|boxes) (?:of|with) (\d+) (\w+) each\. (?:i (?:give away|sell|use) (\d+)\. )?how many \3 (?:are left|remain|in total)',q,re.I):
        return 'math',f'{m[1]}*{m[2]}-{m[4] or 0}'
    return None


def dispatch(request):
    name,arg=request
    if name=='steps69':
        from rank69 import respond
        return respond(arg)
    if name in ('school','school71'):
        if name=='school71':
            from roles71 import predict
        else:
            from math68 import predict
        try:
            result=predict(arg)
        except ZeroDivisionError as exc:
            return str(exc)
        if not result:
            return f'Use /{name} with a short arithmetic story and numeric quantities.'
        return f'Estimated answer: {result[0]} · Inferred calculation: {result[1]}. Check the interpretation.'
    if name in ('program','word'):
        from program10 import respond
        return respond(arg)
    if name=='program09':
        from word09 import respond
        return respond(arg)
    if name=='word07':
        from word07 import respond
        return respond(arg)
    if name=='math':
        if not arg or arg=='help':
            return HELP
        # Symbolic integrals and simplifications can be expensive. Run outside
        # the resident assistant so a failed calculation cannot stall it forever.
        try:
            result=subprocess.run([sys.executable,str(Path(__file__).with_name('math07.py'))],input=arg,text=True,capture_output=True,timeout=8)
        except subprocess.TimeoutExpired:
            return 'Calculation timed out.'
        return result.stdout.strip() or 'Calculation did not complete.'
    try:
        import science07
        if name=='convert':
            return science07.convert(arg)
        return science07.calculate(arg)
    except ImportError:
        return 'Install the STEM dependencies with sh install.sh.'
    except Exception as error:
        return science_error(error)


def science_error(error):
    """Actionable text categories without changing the chat response protocol."""
    prefix = 'Check the formula, units and inputs: '
    try:
        from pint.errors import DimensionalityError, UndefinedUnitError, OffsetUnitCalculusError
    except ImportError:
        return 'STEM dependencies unavailable. Install them with sh install.sh.'
    if isinstance(error, DimensionalityError):
        category, guidance = 'incompatible units', 'Use quantities with the required dimensions; check each field label.'
    elif isinstance(error, UndefinedUnitError):
        category, guidance = 'unknown unit', 'Check spelling and symbol case, e.g. mA, kohm, uF. SI symbols are case-sensitive.'
    elif isinstance(error, OffsetUnitCalculusError):
        category, guidance = 'temperature-unit ambiguity', 'Distinguish absolute temperatures from temperature differences; use K or explicit delta units as required.'
    elif isinstance(error, ZeroDivisionError):
        category, guidance = 'undefined division', 'Check for a zero denominator; the requested result is not defined for these inputs.'
    elif isinstance(error, (OverflowError, FloatingPointError)) or (
            isinstance(error,ValueError) and any(word in str(error).casefold() for word in ('underflow','overflow','no finite','non-finite','nonfinite','rescale'))):
        category, guidance = 'numerical range', 'Check input scale and use more suitable units. This result is not established as zero or infinity.'
    elif isinstance(error, ValueError):
        category, guidance = 'invalid input', 'Correct the stated input requirement and try again.'
    else:
        return prefix+'[calculation unavailable] This calculation could not be completed. Try the documented example; no valid result was established.'
    detail = ' '.join(str(error).split())[:200]
    return prefix+f'[{category}] '+guidance+(' Details: '+detail if detail else '')
