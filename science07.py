"""Dimensioned textbook formulae, atom conservation and local science references."""
from functools import lru_cache
import math
import re
import operator


@lru_cache(maxsize=1)
def registry():
    import pint
    result=pint.UnitRegistry()
    result.define('bpm = 1 / minute')
    for definition in ('water_column_meter = 9806.65 * pascal', 'ten_years = 10 * year',
                       'swedish_tablespoon = 15 * milliliter', 'swedish_teaspoon = 5 * milliliter',
                       'swedish_spice = milliliter', 'swedish_kanna = 2.617 * liter',
                       'swedish_coffee = 150 * milliliter', 'swedish_glass = 200 * milliliter'):
        result.define(definition)
    return result


def unit(text):
    # Unit names and small integral powers only. No evaluation of quantity strings.
    text=text.strip().replace('°C','degC').replace('°F','degF').replace('²','^2').replace('³','^3').replace('·','*')
    if not re.fullmatch(r'[a-zA-ZµμΩ%_]+(?:\^-?[1-9])?(?:(?:\s*[*/]\s*|\s+)[a-zA-ZµμΩ%_]+(?:\^-?[1-9])?)*',text):
        raise ValueError('Use unit symbols such as kg, m/s^2 or J/kg/K')
    return registry().parse_units(text)


def quantity(text,default=None):
    m=re.fullmatch(r'\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(.*?)\s*',text)
    if not m or not math.isfinite(float(m[1])) or not (m[2] or default):
        raise ValueError('Expected a number and unit, e.g. 2.5 kg')
    magnitude = float(m[1])
    # A nonzero lexical input must not silently become an exact zero.
    if magnitude == 0 and any(c in '123456789' for c in re.split('[eE]',m[1])[0]):
        raise ValueError('Nonzero quantity underflowed floating-point range; rescale the units.')
    return registry().Quantity(magnitude,unit(m[2] or default))


# Conversion-only shorthand. Do not redefine electrical C and F in formulas.
ALIASES = {'msk':'swedish_tablespoon','tsk':'swedish_teaspoon','krm':'swedish_spice',
           'kanna':'swedish_kanna','kkp':'swedish_coffee','glas':'swedish_glass',
           'decade':'ten_years','decades':'ten_years','ft-us':'survey_foot','nMi':'nautical_mile','g-force':'standard_gravity',
           'g0':'standard_gravity','ft-cd':'lm/ft^2','ac':'acre','st':'stone',
           'fl-oz':'fluid_ounce','Tbs':'tablespoon','pnt':'pint','Wm':'W*min',
           'Ws':'W*s','mt':'metric_ton','ft-lb':'ft*lbf','°':'degree',
           'Nm':'N*m','cNm':'cN*m','dNm':'dN*m','kgm':'kgf*m','kg-cm':'kgf*cm',
           'lbf-ft':'lbf*ft','lbf-in':'lbf*in','ozf-in':'ozf*in','PS':'metric_horsepower'}

def conversion_unit(raw, other):
    if raw=='mH2O':return 'water_column_meter'
    if raw=='mu' and other in ('ms','s','min','h'):return 'microsecond'
    temp={'F':'degF','C':'degC','R':'degR','K':'K'}
    if raw in temp and other in {*temp,'degC','degF','°F','°C','kelvin','degR'}:
        return temp[raw]
    if raw=='a' and re.search('[²2]$|^(ha|ac|acre)$',other):return 'are'
    if raw=='c' and other.endswith('C'):return 'C'
    if raw=='mil' and other in ('ft','m','in','mm','cm'):return 'thou'
    if raw in ALIASES:return ALIASES[raw]
    raw=raw.replace('fl oz','fluid_ounce')
    raw=re.sub(r'(?<=[a-zA-Zµμ])([23])\b',r'^\1',raw)
    return re.sub(r'[a-zA-Z°]+(?:-[a-zA-Z]+)?|g0',lambda m:ALIASES.get(m[0],m[0]),raw)

def convert(text):
    a,b=re.split(r'\s+to\s+',text.strip(),flags=re.I)
    m=re.fullmatch(r'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(.+)',a)
    if not m:raise ValueError('Expected a number and unit')
    src,dst=conversion_unit(m[2],b),conversion_unit(b,m[2])
    from numeric_range import converted
    value=converted(quantity(m[1]+' '+src), unit(dst))
    # Angular velocity uses radians, frequency counts full cycles.
    angular={'rpm','deg/s','rad/s','degree/s','radian/s','revolution/minute'}
    if src in angular and dst.endswith(('Hz','hertz')):value/=math.tau
    if dst in angular and src.endswith(('Hz','hertz')):value*=math.tau
    if dst in ('degC','degF','°C','°F') and abs(value)<1e-12:
        value=0
    return display(value,b)


def display(value,symbol):
    if isinstance(value,complex) or not math.isfinite(value):
        raise ValueError('No finite real result')
    return f'{value:.10g} {symbol}'


# Argument ordering, expected dimensions and output dimensions are part of the API.
FORMULAS={
    'force':('mass:kg acceleration:m/s^2','N','F = m a',operator.mul),
    'acceleration':('force:N mass:kg','m/s^2','a = F / m',operator.truediv),
    'speed':('distance:m time:s','m/s','v = d / t',operator.truediv),
    'distance':('speed:m/s time:s','m','d = v t',operator.mul),
    'momentum':('mass:kg velocity:m/s','kg*m/s','p = m v',operator.mul),
    'kinetic':('mass:kg speed:m/s','J','K = m v² / 2',lambda m,v:m*v*v/2),
    'potential':('mass:kg height:m','J','E = m g h; g = 9.80665 m/s²',lambda m,h:m*h*quantity('9.80665 m/s^2')),
    'work':('force:N displacement:m','J','W = F d (parallel)',operator.mul),
    'voltage':('current:A resistance:ohm','V','V = I R',operator.mul),
    'current':('voltage:V resistance:ohm','A','I = V / R',operator.truediv),
    'resistance':('voltage:V current:A','ohm','R = V / I',operator.truediv),
    'power':('voltage:V current:A','W','P = V I (DC)',operator.mul),
    'energy':('power:W time:s','J','E = P t',operator.mul),
    'charge':('current:A time:s','C','Q = I t',operator.mul),
    'divider':('supply:V top:ohm bottom:ohm','V','Vout = Vin R₂ / (R₁ + R₂), unloaded',lambda v,a,b:v*b/(a+b)),
    'rc':('resistance:ohm capacitance:F','s','τ = R C',operator.mul),
    'heat':('mass:kg specific_heat:J/kg/K change:K','J','Q = m c ΔT',lambda m,c,t:m*c*t),
    'conduction':('conductivity:W/m/K area:m^2 change:K thickness:m','W','P = k A ΔT / L',lambda k,a,t,l:k*a*t/l),
    'density':('mass:kg volume:m^3','kg/m^3','ρ = m / V',operator.truediv),
    'pressure':('force:N area:m^2','Pa','P = F / A',operator.truediv),
    'hydrostatic':('density:kg/m^3 depth:m','Pa','Gauge P = ρ g h',lambda d,h:d*h*quantity('9.80665 m/s^2')),
    'flow':('area:m^2 speed:m/s','m^3/s','Q = A v',operator.mul),
    'gas':('amount:mol temperature:K volume:m^3','Pa','Ideal gas: P = n R T / V',lambda n,t,v:n*quantity('8.314462618 J/mol/K')*t/v),
    'molarity':('amount:mol volume:L','mol/L','c = n / V',operator.truediv),
    'solute':('concentration:mol/L volume:L','mol','n = c V; concentration and volume refer to the same solution',operator.mul),
    'solution_volume':('amount:mol concentration:mol/L','L','V = n / c; concentration must be positive',operator.truediv),
    'dilution':('stock:mol/L target:mol/L final_volume:L','L','Vstock = c₂ V₂ / c₁; dilute to final volume, not by adding that volume',lambda c1,c2,v:c2*v/c1),
    'gravity':('first:kg second:kg separation:m','N','F = G m₁ m₂ / r²',lambda a,b,r:quantity('6.67430e-11 m^3/kg/s^2')*a*b/r**2),
    'escape':('mass:kg radius:m','m/s','v = √(2GM/r)',lambda m,r:(2*quantity('6.67430e-11 m^3/kg/s^2')*m/r)**.5),
    'orbit':('mass:kg radius:m','s','T = 2π√(r³/GM), circular test orbit',lambda m,r:2*math.pi*(r**3/(quantity('6.67430e-11 m^3/kg/s^2')*m))**.5),
    'lighttime':('distance:m','s','t = d / c in vacuum',lambda d:d/quantity('299792458 m/s')),
    'wave_speed':('frequency:Hz wavelength:m','m/s','v = f λ; frequency in cycles per second, phase speed in the specified medium',operator.mul),
    'wave_frequency':('speed:m/s wavelength:m','Hz','f = v / λ; phase speed and wavelength in the same medium',operator.truediv),
    'wave_length':('speed:m/s frequency:Hz','m','λ = v / f; phase speed and wavelength in the same medium',operator.truediv),
    'photon_energy':('frequency:Hz','J','E = h f; energy per photon, h = 6.62607015e-34 J s',lambda f:quantity('6.62607015e-34 J*s')*f),
    'magnification':('image:m actual:m','dimensionless','M = image size / actual size',operator.truediv),
    'cardiac':('stroke:mL rate:bpm','L/min','Cardiac output = stroke volume × heart rate',operator.mul),
}

BIO={
    'heart':'The heart pumps blood through pulmonary and systemic circulation. Its four chambers are two atria and two ventricles.',
    'lungs':'Oxygen and carbon dioxide diffuse between alveoli and surrounding capillaries.',
    'kidneys':'Nephrons filter blood plasma, reabsorb useful solutes and water, and excrete waste in urine.',
    'liver':'The liver processes nutrients, produces bile and synthesizes many plasma proteins.',
    'neuron':'A neuron transmits signals through changes in membrane voltage and communication at synapses.',
    'dna':'DNA stores hereditary information in nucleotide sequences. In double-stranded DNA, A pairs with T and C with G.',
    'rna':'RNA contains ribose and usually uses uracil instead of thymine. Its roles include information transfer and catalysis.',
    'mitochondria':'Mitochondria produce much of the ATP in many eukaryotic cells through aerobic respiration.',
    'photosynthesis':'Oxygenic photosynthesis converts light energy into chemical energy. A simplified net equation is 6 CO₂ + 6 H₂O → C₆H₁₂O₆ + 6 O₂.',
    'osmosis':'Osmosis is net water movement across a selectively permeable membrane driven by differences in water potential.',
    'mitosis':'Mitosis segregates duplicated chromosomes into two nuclei, usually retaining the chromosome number.',
    'meiosis':'Meiosis reduces chromosome number by half and generates genetically varied reproductive cells.',
}


def formula(name,arg):
    inputs,target,rule,fn=FORMULAS[name]
    if not arg:
        return f'{name}: {inputs} → {target}. {rule}'
    fields=inputs.split()
    parts=arg.split(',')
    if len(parts)!=len(fields):
        raise ValueError('Expected comma-separated '+inputs)
    values=[]
    for field,part in zip(fields,parts, strict=False):
        key,symbol=field.split(':')
        if name in ('wave_speed','wave_frequency','wave_length','photon_energy') and key == 'frequency':
            # Pint treats radians/revolutions as dimensionless, so dimensionality
            # alone cannot distinguish angular rate from cycles per second.
            match = re.fullmatch(r'\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\s*([a-zA-Zµμ]*)\s*', part)
            if not match or not re.fullmatch(r'(?:[munµμkMGT]?Hz|(?:milli|micro|nano|kilo|mega|giga|tera)?hertz)?', match[1]):
                raise ValueError('Use frequency in Hz (cycles per second), not angular frequency')
        raw=quantity(part,symbol)
        if key=='change' and registry().Quantity(0,raw.units).to_base_units().magnitude != 0:
            raise ValueError('Use a temperature difference in K or delta units, not an absolute temperature')
        value=raw.to(unit(symbol))
        if key in ('mass','radius','time','volume','area','thickness','temperature','separation','actual','resistance') and value.magnitude<0:
            raise ValueError(f'{key} must not be negative')
        values.append(value)
    if name in ('wave_speed','wave_frequency','wave_length','photon_energy'):
        for field, value in zip(fields, values, strict=False):
            if value.magnitude <= 0:
                raise ValueError(field.split(':')[0]+' must be positive')
    if name == 'divider':
        if values[1].magnitude < 0 or values[2].magnitude < 0:
            raise ValueError('Divider resistances must not be negative')
        if values[1].magnitude == 0 and values[2].magnitude == 0:
            raise ValueError('At least one divider resistance must be positive')
    if name == 'gas':
        if values[0].magnitude < 0:
            raise ValueError('Amount must not be negative')
        if values[2].magnitude <= 0:
            raise ValueError('Gas volume must be positive')
    if name in ('molarity','solute','solution_volume','dilution'):
        if any(v.magnitude < 0 for v in values):
            raise ValueError('Amount, concentration and volume must not be negative')
        if name == 'molarity' and values[1].magnitude == 0:
            raise ValueError('Solution volume must be positive')
        if name == 'solution_volume' and values[1].magnitude == 0:
            raise ValueError('Concentration must be positive')
        if name == 'dilution':
            if values[0].magnitude <= 0:
                raise ValueError('Stock concentration must be positive')
            if values[2].magnitude <= 0:
                raise ValueError('Final volume must be positive')
            if values[1] > values[0]:
                raise ValueError('Target concentration cannot exceed stock concentration for dilution')
    result=fn(*values).to(unit(target))
    return display(result.magnitude,target)+' · '+rule


def molecule(text):
    import periodictable as pt
    if not re.fullmatch(r'[A-Z(][A-Za-z0-9()]{0,79}',text):
        raise ValueError('Use a neutral formula without leading coefficients, e.g. Ca(OH)2')
    result=pt.formula(text)
    if not result.atoms or any(count<=0 for count in result.atoms.values()):
        raise ValueError('Empty formula')
    return result


def balance(arg):
    import sympy as sp
    left,right=arg.replace('→','->').split('->')
    species=[s.strip() for s in (left+'+'+right).split('+')]
    if len(species)>16:
        raise ValueError('Use up to 16 species')
    split=left.count('+')+1
    atoms=[molecule(s).atoms for s in species]
    matrix=sp.Matrix([[int(row.get(e,0))*(1 if i<split else -1) for i,row in enumerate(atoms)] for e in set().union(*atoms)])
    basis=matrix.nullspace()
    if len(basis)!=1:
        raise ValueError('No unique balance up to scaling')
    v=basis[0]*sp.ilcm(*(a.q for a in basis[0]))
    v=v/sp.gcd_list(list(v))
    if min(v)<=0 or any(matrix*v):
        raise ValueError('No positive balance with these sides')
    terms=[('' if c==1 else str(c)+' ')+s for c,s in zip(v,species, strict=False)]
    return ' + '.join(terms[:split])+' → '+' + '.join(terms[split:])+' (atom counts verified)'


def calculate(text):
    name,_,arg=text.strip().partition(' ')
    name=name.lower()
    if name in ('mechanical','chemistry','biology','programming'):
        from subject_tools import calculate as subject_calculate
        return subject_calculate(name,arg)
    if name=='electronics':
        from electronics_tools import calculate as electronics
        return electronics(arg)
    if name in ('uncertainty','sample','checkunit','fit','weighted'):
        from stem_measurements import calculate as measurements
        return measurements(name+' '+arg)
    if name in FORMULAS:
        return formula(name,arg.strip())
    if name in ('series','parallel'):
        r=[quantity(x,'ohm').to('ohm').magnitude for x in arg.split(',')]
        if min(r)<0:
            raise ValueError('Use nonnegative resistances')
        value=sum(r) if name=='series' else (0 if 0 in r else 1/sum(1/x for x in r))
        return display(value,'ohm')
    if name=='balance':
        return balance(arg)
    if name in ('mass','moles'):
        compound,_,amount=arg.partition(',')
        mass=molecule(compound.strip()).mass
        return display(mass,'g/mol') if name=='mass' else display(quantity(amount,'g').to('g').magnitude/mass,'mol')
    if name=='bio':
        return BIO.get(arg.casefold().strip(),'Biology topics: '+', '.join(BIO))
    if name=='element':
        import periodictable as pt
        e=pt.elements.symbol(arg.strip())
        return f'{e.name} ({e.symbol}) · atomic number {e.number} · atomic mass {e.mass} u'
    if name=='dimensions':
        return str(unit(arg).dimensionality)
    return 'Use /science NAME for argument order. '+', '.join([*FORMULAS,'series','parallel','mass','moles','balance','element','bio','dimensions','uncertainty','sample','checkunit','fit','weighted','electronics','mechanical','chemistry','biology','programming'])
