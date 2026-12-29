"""Bounded educational subject helpers. No code execution or experimental protocols."""
import math
from electronics_catalog import entry

CATALOG = {
 'mechanical': {
  'stress':entry('Nominal axial stress','Uniform axial loading only; not peak stress, allowable stress or structural certification.',('Axial force magnitude','1000 N'),('Cross-sectional area','100 mm^2')),
  'pulley':entry('Idealized pulley effort','Supplied supporting-strand count; no reeving, anchor, rope or lifting-safety validation.',('Load force','400 N'),('Supporting strands','4'),('Overall efficiency','80 %'),('Load travel','0.5 m')),
  'torque':entry('Perpendicular torque','Force perpendicular to lever arm; not a structural rating.',('Force','20 N'),('Lever arm','0.25 m')),
  'lever':entry('Ideal lever','Static balance, perpendicular forces and massless lever; friction omitted.',('Load force','100 N'),('Load arm','0.2 m'),('Effort arm','0.5 m')),
  'spring':entry('Linear spring','Hooke law within the elastic linear regime only.',('Spring constant','100 N/m'),('Deflection magnitude','20 mm')),
  'gear':entry('Simple gear pair','Magnitudes for a single external pair; opposite rotation. No strength/backlash validation.',('Input teeth','20'),('Output teeth','60'),('Input speed','120 rpm'),('Input torque','1 N*m'),('Efficiency','90 %')),
  'shaft':entry('Rotating shaft power','Steady mechanical power; no shaft-strength or bearing check.',('Torque','2 N*m'),('Speed','300 rpm')),
 },
 'chemistry': {
  'amount':entry('Mass to amount','Uses supplied molar mass; no chemical identity, purity or composition inferred.',('Sample mass','10 g'),('Molar mass','18.015 g/mol')),
  'particles':entry('Amount to entity count','Specify the counted entity separately (atom, molecule, ion, etc.); no chemical identity inferred.',('Amount of substance','2 mol')),
  'masspercent':entry('Mass percentage','Total mass includes solute; not volume percent or a preparation procedure.',('Solute mass','5 g'),('Total solution mass','100 g')),
  'yield':entry('Percent yield','User supplies theoretical yield; does not infer reaction conditions or purity.',('Actual yield','8 g'),('Theoretical yield','10 g')),
 },
 'biology': {
  'compare':entry('Equal-length DNA comparison','Position-by-position only, same orientation assumed. N is unknown; no alignment or biological inference.',('First sequence','ACGTN'),('Second sequence','ACGTA')),
  'scalebar':entry('Microscopy scale-bar calibration','Measure bar and feature in the same image scale; no resolution or diagnostic inference.',('Displayed scale-bar length','20 mm'),('Actual scale-bar length','10 um'),('Displayed feature length','50 mm')),
  'dna':entry('DNA composition and reverse complement','Generic sequence analysis only; no organism identification or functional/safety inference. N is unknown.',('DNA sequence','ACGTNNACGC')),
  'magnification':entry('Linear image magnification','Lengths must refer to the same feature; not resolution or optical quality.',('Image length','20 mm'),('Actual feature length','10 um')),
 },
 'programming': {
  'inspect':entry('Static Python check','Syntax and a small lint checklist only. Never executes code or proves correctness/security.',('Python source','def add(a, b): return a + b')),
 },
}


def quantity(text, target, positive=False):
    from science07 import quantity as parse
    from numeric_range import converted
    value=converted(parse(text), target)
    if not math.isfinite(value) or value<0 or (positive and value==0):
        raise ValueError('Use finite '+('positive' if positive else 'nonnegative')+' '+target+' values.')
    return value


def calculate(subject, text):
    if subject not in CATALOG or len(text)>8000:
        raise ValueError('Choose a supported subject and use at most 8000 characters.')
    command,_,argument=text.strip().partition(' ')
    if not text.strip() or command=='help':
        return '\n'.join('/science '+subject+' '+key+' '+', '.join(field['example'] for field in spec['fields']) for key,spec in CATALOG[subject].items())
    spec=CATALOG[subject].get(command)
    if not spec:
        raise ValueError('Unknown operation. Use /science '+subject+' help.')
    if subject=='programming':
        return inspect_python(argument)
    if subject=='biology' and command=='dna':
        return dna(argument)
    fields=[part.strip() for part in argument.split(',')]
    if len(fields)!=len(spec['fields']):
        raise ValueError('Expected: '+', '.join(field['label'] for field in spec['fields']))
    if subject=='biology' and command=='compare':
        return compare_dna(*fields)
    if subject=='mechanical':
        if command=='stress':
            force,area=quantity(fields[0],'N'),quantity(fields[1],'m^2',True)
            result=f'Nominal axial stress magnitude = {force/area:.10g} Pa; stress = force/cross-sectional area.\nUniform direct axial load assumed; does not model bending, torsion, buckling, stress concentrations, fatigue or allowable material strength.'
        elif command=='torque':
            force,arm=quantity(fields[0],'N'),quantity(fields[1],'m')
            result=f'Torque magnitude = {force*arm:.10g} N*m; tau = F*r (perpendicular force).'
        elif command=='lever':
            force,load,effort=quantity(fields[0],'N'),quantity(fields[1],'m',True),quantity(fields[2],'m',True)
            result=f'Required effort magnitude = {force*load/effort:.10g} N; F_effort = F_load*r_load/r_effort.\nIdeal mechanical advantage = {effort/load:.10g}'
        elif command=='spring':
            constant,deflection=quantity(fields[0],'N/m',True),quantity(fields[1],'m')
            result=f'Restoring force magnitude = {constant*deflection:.10g} N; F = k*x\nStored energy = {.5*constant*deflection*deflection:.10g} J; E = k*x^2/2'
        elif command=='pulley':
            load=quantity(fields[0],'N')
            if not fields[1].isascii() or not fields[1].isdigit() or not 1<=int(fields[1])<=100:
                raise ValueError('Use an integer supporting-strand count from 1 to 100.')
            strands=int(fields[1]); efficiency=quantity(fields[2],'dimensionless',True)
            travel=quantity(fields[3],'m')
            if efficiency>1: raise ValueError('Efficiency must not exceed 100%.')
            effort=load/(strands*efficiency)
            result=(f'Estimated effort magnitude = {effort:.10g} N; F = load/(strands*efficiency)\n'
                    f'Ideal rope travel = {strands*travel:.10g} m\n'
                    f'Load work = {load*travel:.10g} J\n'
                    f'Estimated input work = {load*travel/efficiency:.10g} J\n'
                    'Assumes the stated number of supporting strands with ideal geometry and a supplied overall lifting efficiency. '
                    'Does not count strands from a diagram, determine anchor forces, include pulley/rope weight, '
                    'or assess descent/braking or safe working loads.')
        elif command=='gear':
            if any(not field.isascii() or not field.isdigit() or not 1<=int(field)<=100000 for field in fields[:2]):
                raise ValueError('Use integer tooth counts from 1 to 100000.')
            incoming,outgoing=map(int,fields[:2])
            speed,torque,efficiency=quantity(fields[2],'rpm'),quantity(fields[3],'N*m'),quantity(fields[4],'dimensionless',True)
            if efficiency>1: raise ValueError('Efficiency must not exceed 100%.')
            ratio=outgoing/incoming
            result=f'Gear reduction ratio = {ratio:.10g}\nOutput speed magnitude = {speed/ratio:.10g} rpm\nOutput torque magnitude = {torque*ratio*efficiency:.10g} N*m\nInput power = {torque*speed*math.tau/60:.10g} W\nOutput power = {torque*speed*math.tau/60*efficiency:.10g} W\nSingle external gear pair rotates in opposite directions. Power loss follows the supplied efficiency, not a measured value.'
        else:
            torque,speed=quantity(fields[0],'N*m'),quantity(fields[1],'rpm')
            result=f'Shaft power = {torque*speed*math.tau/60:.10g} W; P = tau*omega, omega = 2*pi*rpm/60.'
        result+='\nTextbook static/steady idealization: check geometry, friction, dynamic loads, elastic limits, fatigue and manufacturer ratings. Not structural certification or lifting/machine safety approval.'
    elif subject=='chemistry':
        if command=='amount':
            mass,molar=quantity(fields[0],'g'),quantity(fields[1],'g/mol',True)
            result=f'Amount of substance = {mass/molar:.10g} mol; n = mass/molar mass.\nSample is assumed entirely the specified substance with the supplied molar mass; hydrates, mixtures and purity are not resolved.'
        elif command=='particles':
            amount=quantity(fields[0],'mol')
            result=f'Entity count = {amount*6.02214076e23:.10g}; N = n*N_A, N_A = 6.02214076e23 mol^-1 (exact SI constant).\nSpecify the entity being counted; this does not convert mass to amount or infer dissociation/speciation. Input amount and floating-point/display precision still limit numerical accuracy.'
        else:
            actual,total=quantity(fields[0],'g'),quantity(fields[1],'g',True)
            percent=100*(actual/total)
            if command=='masspercent':
                if actual>total: raise ValueError('Solute mass cannot exceed total solution mass.')
                result=f'Mass percentage = {percent:.10g} %; 100*solute mass/total solution mass.'
            else:
                result=f'Percent yield = {percent:.10g} %; 100*actual/theoretical yield.'
                if actual>total: result+='\nAbove 100%: check purity, solvent/moisture, measurements and theoretical-yield assumptions.'
        result+='\nNo reaction feasibility, chemical identity/purity, hazard assessment or laboratory procedure is inferred.'
    else:
        if command=='scalebar':
            displayed,actual,feature=(quantity(value,'m',True) for value in fields)
            result=(f'Estimated actual feature length = {feature/displayed*actual*1e6:.10g} um; Lfeature = displayed feature * actual bar / displayed bar.\n'
                    'Bar and feature must share the same image calibration and scaling. Cropping/resizing must not change their relative scale; '
                    'image distortion, perspective and measurement uncertainty are not corrected. No resolution or diagnosis is inferred.')
        else:
            image,actual=quantity(fields[0],'m',True),quantity(fields[1],'m',True)
            result=f'Linear magnification = {image/actual:.10g} x; image length/actual feature length.\nUse calibrated lengths of the same feature. Display resizing changes image magnification; this does not measure resolution or establish a diagnosis.'
    import re
    if re.search(r'(?<![A-Za-z])(?:inf|nan)(?![A-Za-z])',result,re.I):
        raise ValueError('No finite result; rescale inputs.')
    return result


def dna(text):
    sequence=''.join(text.upper().split())
    if not sequence or len(sequence)>4000 or any(base not in 'ACGTN' for base in sequence):
        raise ValueError('Use 1–4000 DNA bases A/C/G/T/N; no FASTA headers or other symbols.')
    known=len(sequence)-sequence.count('N'); gc=sequence.count('G')+sequence.count('C')
    fraction=f'{100*gc/known:.10g} %' if known else 'undefined (all bases unknown)'
    complement=sequence.translate(str.maketrans('ACGTN','TGCAN'))[::-1]
    return (f'Length = {len(sequence)} bases\nCounts: '+', '.join(f'{base}={sequence.count(base)}' for base in 'ACGTN')+
            f'\nGC among known A/C/G/T bases = {fraction}\nGC bounds including unknown N = {100*gc/len(sequence):.10g} to {100*(gc+sequence.count("N"))/len(sequence):.10g} %\n'
            f'Reverse complement (5-prime to 3-prime) = {complement}\n'
            'Assumes input is DNA written 5-prime to 3-prime. N remains unknown. No organism, expression, pathogenicity, biological function or experimental suitability is inferred.')


def inspect_python(source):
    import ast
    if not source.strip() or len(source)>6000:
        raise ValueError('Use 1–6000 characters of Python source; no execution occurs.')
    try:
        tree=ast.parse(source)
    except SyntaxError as error:
        return f'Python syntax error at line {error.lineno}, column {error.offset}: {error.msg}. Code was not executed.'
    except (RecursionError,MemoryError) as error:
        raise ValueError('Source is too complex for this bounded static check.') from error
    nodes=list(ast.walk(tree))
    if len(nodes)>2000: raise ValueError('Use source with at most 2000 syntax nodes.')
    # Compile validates context restrictions ast.parse alone does not enforce.
    # Producing a code object does NOT execute it or import source dependencies.
    import warnings
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',SyntaxWarning)
            compile(tree,'<grove-static-check>','exec',dont_inherit=True)
    except SyntaxError as error:
        return f'Python context/syntax error at line {error.lineno}, column {error.offset}: {error.msg}. Code was not executed.'
    except (RecursionError,MemoryError) as error:
        raise ValueError('Source is too complex for this bounded static check.') from error
    findings=[]
    for node in nodes:
        line=getattr(node,'lineno',0)
        if isinstance(node,ast.Dict):
            seen=set()
            for key in node.keys:
                if isinstance(key,ast.Constant) and isinstance(key.value,(str,int,float,bytes,bool,type(None))):
                    if key.value in seen:
                        findings.append(f'Line {getattr(key,"lineno",line)}: duplicate literal dictionary key overwrites an earlier value.')
                    seen.add(key.value)
        if isinstance(node,ast.Assert) and isinstance(node.test,ast.Tuple) and node.test.elts:
            findings.append(f'Line {line}: nonempty tuple assertion is always truthy; check assert syntax.')
        if isinstance(node,ast.Compare):
            operands=[node.left]+node.comparators
            for index,operation in enumerate(node.ops):
                if isinstance(operation,(ast.Is,ast.IsNot)) and any(
                    isinstance(value,ast.Constant) and value.value is not None and not isinstance(value.value,bool)
                    for value in operands[index:index+2]):
                    findings.append(f'Line {line}: identity comparison with a value literal; consider == or != for value equality.')
                    break
        if isinstance(node,ast.ExceptHandler) and node.type is None:
            findings.append(f'Line {line}: bare except can hide interrupts and unexpected failures.')
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            if any(isinstance(value,(ast.List,ast.Dict,ast.Set)) for value in node.args.defaults+node.args.kw_defaults if value is not None):
                findings.append(f'Line {line}: mutable default argument is shared across calls.')
        if isinstance(node,ast.Call):
            if isinstance(node.func,ast.Name) and node.func.id in ('eval','exec'):
                findings.append(f'Line {line}: dynamic code execution requires careful trust-boundary review.')
            if any(keyword.arg=='shell' and isinstance(keyword.value,ast.Constant) and keyword.value.value is True for keyword in node.keywords):
                findings.append(f'Line {line}: shell=True requires careful input/quoting review.')
    return 'Python syntax parsed; code was NOT executed.\n'+('\n'.join(findings[:20]) if findings else 'No findings in the limited checklist.')+'\nThis is not a type checker, test run or correctness/security proof. Aliases, data flow, dependencies and runtime behavior are not analyzed.'


def compare_dna(first, second):
    sequences=[''.join(text.upper().split()) for text in (first,second)]
    if any(not sequence or len(sequence)>4000 or any(base not in 'ACGTN' for base in sequence) for sequence in sequences):
        raise ValueError('Each sequence must contain 1–4000 DNA bases A/C/G/T/N.')
    first,second=sequences
    if len(first)!=len(second):
        raise ValueError('Sequences must have equal length; this tool does not perform sequence alignment.')
    unknown=sum(a=='N' or b=='N' for a,b in zip(first,second, strict=False))
    compared=len(first)-unknown
    matches=sum(a==b and a!='N' for a,b in zip(first,second, strict=False))
    mismatches=compared-matches
    known_identity=f'{100*matches/compared:.10g} %' if compared else 'undefined (no fully known positions)'
    return (f'Length = {len(first)} bases\nKnown position matches = {matches}\nKnown position mismatches = {mismatches}\n'
            f'Positions with unknown N = {unknown}\nIdentity among fully known positions = {known_identity}\n'
            f'Full-length identity bounds with unknowns = {100*matches/len(first):.10g} to {100*(matches+unknown)/len(first):.10g} %\n'
            'Position-by-position comparison; same orientation and pre-aligned equal lengths assumed. '
            'Even N versus N is unknown, not a confirmed match. No alignment, variant interpretation, organism identification, function or safety inference is made.')
