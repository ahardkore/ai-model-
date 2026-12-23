"""Bounded low-voltage textbook electronics estimates; not circuit certification."""
import math

HELP = '''/science electronics pullup 3.3 V, 4.7 kohm, 100 pF
/science electronics battery 10 Wh, 2 W, 85 %
/science electronics bands yellow violet red gold
/science electronics loadeddivider 5 V, 10 kohm, 10 kohm, 10 kohm
/science electronics led 5 V, 2 V, 10 mA
/science electronics resistor 5 V, 330 ohm, 0.25 W, 5 %
/science electronics rcfilter 10 kohm, 100 nF
/science electronics rccharge 10 kohm, 100 uF, 5 V, 1 s
/science electronics rcdischarge 10 kohm, 100 uF, 5 V, 1 s
/science electronics logic 0.4 V, 2.9 V, 0.8 V, 2 V, 3.3 V, 3.6 V
/science electronics linearreg 12 V, 5 V, 200 mA
/science electronics capacitive 1 kHz, 100 nF
/science electronics inductive 1 kHz, 10 mH
Logic arguments: VOLmax, VOHmin, VILmax, VIHmin, maximum output voltage, receiver absolute maximum input voltage.
Linear regulator arguments: input voltage, output voltage, load current.
Reactance arguments: frequency (cycles/second, Hz), capacitance or inductance.
Pull-up arguments: rail voltage, resistance, total bus capacitance; ideal open-drain RC model.
Battery arguments: usable battery-side energy, constant load power, conversion efficiency.
Bands: four or five colors, in reading order; no image recognition.
Loaded divider arguments: supply, top resistor, bottom resistor, load across bottom.
LED arguments: supply, forward drop, target current. E12 resistor rounds upward.
Resistor arguments: applied DC voltage, resistance, rated power, resistance tolerance.
RC transient arguments: resistance, capacitance, supply/initial voltage, elapsed time.
Estimates for isolated low-voltage DC circuits only; no mains or safety certification.'''
SAFETY = ('Check datasheets, tolerances, temperature derating and fault conditions. '
          'Raspberry Pi GPIO is not 5 V tolerant; do not drive motors/relays directly from GPIO. '
          'Use suitable drivers and protection. Low voltage can still deliver hazardous current or stored energy.')
E12 = (1.0,1.2,1.5,1.8,2.2,2.7,3.3,3.9,4.7,5.6,6.8,8.2)


def number(text, target, *, positive=False, maximum=None):
    from science07 import quantity
    value=quantity(text).to(target).magnitude
    if not math.isfinite(value) or value < 0 or (positive and value==0):
        raise ValueError('Use finite '+('positive' if positive else 'nonnegative')+' '+target+' quantities.')
    if maximum is not None and value>maximum:
        raise ValueError(f'This helper is limited to {maximum:g} {target}; no mains/high-voltage design support.')
    return value


def preferred_resistor(value):
    # Bounded engineering range prevents meaningless under/overflow decade math.
    if not 1e-3<=value<=1e9:
        raise ValueError('Computed resistance must be between 0.001 ohm and 1 Gohm for E12 selection.')
    decade=10**math.floor(math.log10(value))
    candidates=[item*scale for scale in (decade/10,decade,decade*10) for item in E12]
    # Never select below required resistance, including near a rounding boundary.
    return next(candidate for candidate in sorted(candidates) if candidate>=value)


def calculate(text):
    if len(text)>2000:
        raise ValueError('Electronics input is limited to 2000 characters.')
    command,_,argument=text.strip().partition(' ')
    command=command.casefold()
    if not argument or argument=='help':
        return HELP
    fields=[part.strip() for part in argument.split(',')]
    def count(n):
        if len(fields)!=n:
            raise ValueError(HELP)
    if command=='bands':
        return color_bands(argument)+'\n'+SAFETY
    if command=='loadeddivider':
        count(4)
        supply=number(fields[0],'V',maximum=60)
        top,bottom,load=[number(value,'ohm',positive=True) for value in fields[1:]]
        # Stay inside a practical bounded component range and avoid overflow in
        # sums/products. This is not a milliohm shunt/leakage-precision model.
        if any(not 1e-3<=value<=1e12 for value in (top,bottom,load)):
            raise ValueError('Divider resistances must be between 0.001 ohm and 1 Tohm.')
        small,large=sorted((bottom,load))
        equivalent=small/(1+small/large)
        unloaded=supply*(bottom/(top+bottom))
        output=supply*(equivalent/(top+equivalent))
        source_current=supply/(top+equivalent)
        bottom_current=output/bottom
        load_current=output/load
        source_impedance=min(top,bottom)/(1+min(top,bottom)/max(top,bottom))
        error=(unloaded-output)/unloaded*100 if unloaded else 0
        lines=[f'Unloaded output = {unloaded:.10g} V; Vin*Rbottom/(Rtop+Rbottom)',
               f'Loaded output = {output:.10g} V; Vin*(Rbottom||Rload)/(Rtop+(Rbottom||Rload))',
               f'Loading reduction from unloaded output = {error:.10g} %',
               f'Unloaded Thevenin resistance = {source_impedance:.10g} ohm; Rtop||Rbottom',
               f'Supply current = {source_current:.10g} A',
               f'Bottom-resistor current = {bottom_current:.10g} A',
               f'Load current = {load_current:.10g} A',
               f'Top-resistor dissipation = {(supply-output)*source_current:.10g} W',
               f'Bottom-resistor dissipation = {output*bottom_current:.10g} W',
               f'Load dissipation = {output*load_current:.10g} W',
               'Ideal fixed DC supply and purely resistive load across the bottom resistor assumed. '
               'No tolerances, resistor ratings, ADC sampling transients, input leakage, clamps, '
               'power-off backfeeding or dynamic loading are checked. A divider is not a regulated supply '
               'or a universally suitable bidirectional logic-level shifter.']
    elif command=='pullup':
        count(3)
        voltage=number(fields[0],'V',positive=True,maximum=60)
        resistance=number(fields[1],'ohm',positive=True)
        capacitance=number(fields[2],'F',positive=True)
        tau=resistance*capacitance
        if not math.isfinite(tau) or tau==0:
            raise ValueError('No finite nonzero pull-up RC time constant; rescale inputs.')
        current=voltage/resistance
        lines=[f'Ideal LOW-state sink current (VOL = 0) = {current:.10g} A; I = Vrail/R',
               f'Ideal LOW-state resistor dissipation = {voltage*current:.10g} W; P = Vrail^2/R',
               f'RC time constant = {tau:.10g} s',
               f'Rise time, 10%-90% of rail = {math.log(9)*tau:.10g} s',
               f'Rise time, 30%-70% of rail = {math.log(7/3)*tau:.10g} s',
               'Ideal passive pull-up charging total lumped capacitance from 0 V; LOW held at 0 V. '
               'These are rail-percentage crossings, not receiver logic thresholds. '
               'Check the exact bus standard and datasheet rise-time definition; no maximum bus clock is inferred. '
               'Verify sink capability/VOL, receiver recommended voltage limits, leakage, existing parallel pull-ups, '
               'power domains, cable/transmission-line effects and resistor ratings. '
               'No bus compliance or GPIO safety is established.']
    elif command=='battery':
        count(3)
        energy=number(fields[0],'Wh',positive=True)
        load=number(fields[1],'W',positive=True)
        efficiency=number(fields[2],'dimensionless',positive=True)
        if efficiency>1:
            raise ValueError('Efficiency must be greater than 0 and at most 100%; use e.g. 85 %.')
        delivered=energy*efficiency
        hours=delivered/load
        if delivered==0 or hours==0:
            raise ValueError('Runtime/energy underflowed; rescale inputs.')
        lines=[f'Estimated energy delivered to load = {delivered:.10g} Wh',
               f'Idealized runtime = {hours:.10g} h; t = usable battery-side Wh * efficiency / load W',
               f'Equivalent battery-side constant power estimate = {load/efficiency:.10g} W',
               'Use measured/validated usable energy for the actual load, cutoff and conditions, not unqualified nameplate capacity. '
               'Assumes constant load and conversion efficiency; standby losses, startup peaks, aging, temperature, '
               'discharge-rate effects, converter dropout and protection cutoff can shorten runtime. '
               'Do not substitute mAh for Wh or mix battery-side and output-side energy. '
               'This does not size a charger, establish allowable discharge current, select cells, '
               'or verify battery protection/thermal safety.']
    elif command=='led':
        count(3)
        supply=number(fields[0],'V',positive=True,maximum=60)
        forward=number(fields[1],'V',positive=True,maximum=60)
        current=number(fields[2],'A',positive=True)
        if supply<=forward:
            raise ValueError('Supply must exceed LED forward voltage; no positive resistor headroom exists.')
        required=(supply-forward)/current
        resistor=preferred_resistor(required)
        actual=(supply-forward)/resistor
        power=(supply-forward)*actual
        lines=[f'Ideal resistance = {required:.10g} ohm; R = (Vs - Vf)/I',
               f'E12 nominal resistance (rounded up) = {resistor:.10g} ohm',
               f'Estimated nominal LED current = {actual:.10g} A',
               f'Nominal resistor dissipation = {power:.10g} W; P = (Vs - Vf)^2/R',
               f'Starting power-rating target (2x nominal dissipation) = {2*power:.10g} W',
               'The 2x target is a heuristic, not a thermal guarantee. Fixed Vf and ideal supply assumed. '
               'E12 spacing does not specify tolerance. Check maximum supply, minimum LED Vf and minimum resistor value for worst-case current. '
               'No LED current/power limit, GPIO drive capability or actual component rating has been verified.']
    elif command=='resistor':
        count(4)
        voltage=number(fields[0],'V',maximum=60)
        resistance=number(fields[1],'ohm',positive=True)
        rated=number(fields[2],'W',positive=True)
        tolerance=number(fields[3],'dimensionless')
        if tolerance>=1:
            raise ValueError('Resistance tolerance must be below 100%. Use e.g. 5 %.')
        minimum=resistance*(1-tolerance)
        if minimum<=0:
            raise ValueError("Minimum resistance underflowed; rescale inputs.")
        current=voltage/minimum
        worst=voltage*current
        utilization=worst/rated
        lines=[f'Nominal dissipation = {voltage**2/resistance:.10g} W; P = V^2/R',
               f'Minimum resistance = {minimum:.10g} ohm',
               f'Maximum current at stated voltage = {current:.10g} A',
               f'Worst-case dissipation for stated resistance tolerance = {worst:.10g} W',
               f'Rated-power utilization = {100*utilization:.10g} %',
               ('WARNING: exceeds stated power rating.' if worst>rated else
                'At or below stated nominal rating only; thermal suitability has NOT been established.'),
               'Assumes fixed applied DC voltage. Supply tolerance, ambient temperature, package derating, '
               'working-voltage/pulse limits, mounting and fault conditions are not included.']
    elif command=='logic':
        count(6)
        low_out,high_out,low_in,high_in,maximum,absolute = [number(value,'V',maximum=60) for value in fields]
        if not low_out<=high_out<=maximum or not low_in<high_in<=absolute:
            raise ValueError('Require VOLmax <= VOHmin <= maximum output, and VILmax < VIHmin <= receiver absolute maximum.')
        low_margin=low_in-low_out
        high_margin=high_out-high_in
        lines=[f'Static LOW noise margin = {low_margin:.10g} V; VILmax - VOLmax',
               f'Static HIGH noise margin = {high_margin:.10g} V; VOHmin - VIHmin',
               ('WARNING: a static logic threshold is not guaranteed.' if min(low_margin,high_margin)<0 else
                'WARNING: zero noise margin leaves no allowance for noise.' if min(low_margin,high_margin)==0 else
                'Positive static noise margins for the supplied limits only.'),
               ('WARNING: maximum output exceeds receiver absolute maximum input voltage.' if maximum>absolute else
                'Supplied maximum output does not exceed supplied absolute maximum; this is not a recommended operating-limit check.'),
               'Use worst-case datasheet limits at the actual supply, temperature and drive/load current. '
               'Common ground and nonnegative unipolar signals assumed. Absolute maximum is a damage limit, not a design target. '
               'Receiver recommended input limits, undershoot/overshoot, edge timing, leakage/loading, '
               'power-off backfeeding and open-drain pull-ups are not verified. No automatic level-shifter design is performed.']
    elif command=='linearreg':
        count(3)
        incoming=number(fields[0],'V',positive=True,maximum=60)
        outgoing=number(fields[1],'V',positive=True,maximum=60)
        current=number(fields[2],'A')
        if incoming<=outgoing:
            raise ValueError('Input must exceed output for this linear-regulator estimate; dropout headroom must be checked separately.')
        loss=(incoming-outgoing)*current
        lines=[f'Load output power = {outgoing*current:.10g} W; Pout = Vout*Iload',
               f'Regulator dissipation estimate = {loss:.10g} W; Ploss = (Vin-Vout)*Iload',
               ('Idealized load-path efficiency = undefined at zero load.' if current==0 else
                f'Idealized load-path efficiency = {100*outgoing/incoming:.10g} %; efficiency = Vout/Vin'),
               'Ignores quiescent/ground-pin current and external components; zero-load loss is NOT established as zero. '
               'Check actual dropout at load, input/output/current ratings, transient behavior, capacitors/stability, '
               'thermal resistance and maximum junction temperature. These numbers do not establish safe operation or heatsink adequacy. '
               'This is a linear regulator, not a switching-converter model.']
    elif command in ('capacitive','inductive'):
        count(2)
        # Dimension analysis alone cannot distinguish angular frequency from Hz.
        import re
        if not re.fullmatch(r'\s*[+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\s*(?:[munµμkMGT]?Hz|(?:milli|micro|nano|kilo|mega|giga|tera)?hertz)\s*',fields[0]):
            raise ValueError('Use frequency in Hz (cycles per second), not rad/s or rpm.')
        frequency=number(fields[0],'Hz',positive=True)
        component=number(fields[1],'F' if command=='capacitive' else 'H',positive=True)
        if command=='capacitive':
            reactance=(1/math.tau/frequency)/component
            rule='Xc = 1/(2*pi*f*C); Zc = -j*Xc'
        else:
            reactance=math.tau*(frequency*component)
            rule='Xl = 2*pi*f*L; Zl = +j*Xl'
        if not math.isfinite(reactance) or reactance==0:
            raise ValueError('No finite positive reactance; rescale inputs.')
        lines=[f'Reactance magnitude = {reactance:.10g} ohm',f'Formula: {rule}',
               'Ideal sinusoidal steady-state component only. Phase is relative to the same passive sign convention. '
               'Ignores ESR, winding resistance, core saturation, parasitics, self-resonance and frequency-dependent ratings. '
               'No current/voltage/power rating or complete circuit impedance has been verified.']
    elif command in ('rcfilter','rccharge','rcdischarge'):
        count(2 if command=='rcfilter' else 4)
        resistance=number(fields[0],'ohm',positive=True)
        capacitance=number(fields[1],'F',positive=True)
        tau=resistance*capacitance
        if not math.isfinite(tau) or tau==0:
            raise ValueError('No finite nonzero RC time constant; rescale inputs.')
        cutoff=(1/tau)/math.tau
        lines=[f'Time constant = {tau:.10g} s; tau = R*C',
               f'First-order cutoff (-3 dB) = {cutoff:.10g} Hz; fc = 1/(2*pi*R*C)']
        if command!='rcfilter':
            voltage=number(fields[2],'V',maximum=60)
            time=number(fields[3],'s')
            factor=math.exp(-time/tau)
            vc=voltage*(-math.expm1(-time/tau)) if command=='rccharge' else voltage*factor
            current=voltage/resistance*factor
            energy=.5*capacitance*vc*vc
            lines += [f'Capacitor voltage at t = {time:.10g} s: {vc:.10g} V',
                      f'Resistor current magnitude at t: {current:.10g} A',
                      f'Capacitor stored energy at t = {energy:.10g} J; E = C*V^2/2',
                      ('Charge from zero: Vc = Vs*(1-exp(-t/tau)).' if command=='rccharge' else
                       'Discharge from stated initial voltage: Vc = V0*exp(-t/tau); current flows in the discharge direction.')]
        lines.append('Ideal R/C, negligible loading/source impedance, and constant component values assumed. '
                     'Filter cutoff applies to an unloaded first-order RC low/high-pass network, not arbitrary circuits. '
                     'Capacitor voltage rating, polarity, leakage/ESR, initial/peak resistor power and safe discharge have not been checked.')
    else:
        raise ValueError(HELP)
    # All displayed calculations must remain finite, not just parsed inputs.
    output='\n'.join(lines)
    import re
    if re.search(r'(?<![A-Za-z])(?:inf|nan)(?![A-Za-z])',output,re.I):
        raise ValueError('No finite result; check the input scale.')
    return output+'\n'+SAFETY


def color_bands(argument):
    """IEC-style common four/five-band nominal value and stated tolerance only."""
    import re
    colors=[color.casefold().replace('grey','gray') for color in re.split(r'[\s,]+',argument.strip()) if color]
    if len(colors) not in (4,5):
        raise ValueError('Use four or five colors in reading order; six-band and single-band parts are not supported.')
    digits={name:index for index,name in enumerate(('black','brown','red','orange','yellow','green','blue','violet','gray','white'))}
    multiplier=dict(digits,gold=-1,silver=-2)
    tolerances={'brown':1,'red':2,'green':.5,'blue':.25,'violet':.1,'gray':.05,'gold':5,'silver':10}
    significant=colors[:-2]
    if significant[0]=='black' or any(color not in digits for color in significant):
        raise ValueError('Significant bands must be digit colors, with a nonblack first band.')
    if colors[-2] not in multiplier or colors[-1] not in tolerances:
        raise ValueError('Invalid multiplier or tolerance color for a common four/five-band resistor.')
    nominal=int(''.join(str(digits[color]) for color in significant))*10.0**multiplier[colors[-2]]
    tolerance=tolerances[colors[-1]]
    return (f'Nominal resistance = {nominal:.10g} ohm\nTolerance = +/- {tolerance:.10g} %\n'
            f'Stated tolerance interval = {nominal*(1-tolerance/100):.10g} to {nominal*(1+tolerance/100):.10g} ohm\n'
            'Assumes a common four/five-band resistor read in the supplied direction. '
            'Color interpretation is user-supplied; ambiguous orientation and special markings require verification. '
            'No power rating, working-voltage rating, temperature coefficient, aging or part identity is inferred. '
            'Measure only with power removed and stored energy safely discharged; in-circuit paths can alter resistance readings.')
