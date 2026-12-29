"""Qualitative naive physics: coupled tanks and block stability (items 213/214).

Present-scope commonsense physics with explicit equations, not learned
intuition: connected vessels equalize through a pipe whose flow is
proportional to the level difference; inflows/outflows are constant;
integration is bounded explicit Euler with overflow/underflow events
reported. Block-on-incline checks slip (tan(theta) vs friction) and
tipping (center-of-mass projection vs base edge).
"""
import math

MAX_VESSELS = 8
MAX_STEPS = 2000
MAX_VALUE = 1e5


def _number(value, label, allow_zero=True):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or abs(value) > MAX_VALUE:
        raise ValueError('%s must be a finite number within bounds.' % label)
    if not allow_zero and value == 0:
        raise ValueError('%s must be nonzero.' % label)
    return float(value)


def _name(value, label='vessel'):
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError('%s names must be short nonempty text.' % label.capitalize())
    return value.strip()


def _trend(before, after):
    tol = 1e-9
    if after > before + tol:
        return 'rising'
    if after < before - tol:
        return 'falling'
    return 'steady'


def tanks(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    raw_vessels = spec.get('vessels')
    if not isinstance(raw_vessels, list) or not 1 <= len(raw_vessels) <= MAX_VESSELS:
        raise ValueError('vessels must list 1 to %d entries.' % MAX_VESSELS)
    vessels = {}
    order = []
    for entry in raw_vessels:
        if not isinstance(entry, dict):
            raise ValueError('Each vessel needs name/height/area/level and rates.')
        name = _name(entry.get('name'))
        if name in vessels:
            raise ValueError('Vessel names must be unique.')
        height = _number(entry.get('height'), 'height', allow_zero=False)
        area = _number(entry.get('area'), 'area', allow_zero=False)
        level = _number(entry.get('level', 0), 'level')
        if height <= 0 or area <= 0 or not 0 <= level <= height:
            raise ValueError('Vessels need positive height/area and level within height.')
        vessels[name] = dict(height=height, area=area, level=level,
                             inflow=_number(entry.get('inflow', 0), 'inflow'),
                             outflow=_number(entry.get('outflow', 0), 'outflow'))
        order.append(name)
    links = []
    raw_links = spec.get('links') or []
    if not isinstance(raw_links, list) or len(raw_links) > 32:
        raise ValueError('links must list at most 32 pipe connections.')
    for link in raw_links:
        if not (isinstance(link, (list, tuple)) and len(link) == 2) \
                and not (isinstance(link, dict) and 'a' in link and 'b' in link):
            raise ValueError('Links must be [a, b] pairs or {a, b, conductance}.')
        if isinstance(link, dict):
            a, b = _name(link['a']), _name(link['b'])
            conductance = _number(link.get('conductance', 1.0), 'conductance')
        else:
            a, b = _name(link[0]), _name(link[1])
            conductance = 1.0
        if a not in vessels or b not in vessels or a == b:
            raise ValueError('Links must join two distinct declared vessels.')
        if conductance < 0:
            raise ValueError('Conductance must be nonnegative.')
        links.append((a, b, conductance))
    steps = spec.get('steps', 100)
    if isinstance(steps, bool) or not isinstance(steps, int) or not 1 <= steps <= MAX_STEPS:
        raise ValueError('steps must be an integer 1 to %d.' % MAX_STEPS)
    dt = _number(spec.get('dt', 0.1), 'dt', allow_zero=False)
    if dt <= 0:
        raise ValueError('dt must be positive.')
    initial = {n: vessels[n]['level'] for n in order}
    events = []
    for step in range(steps):
        flows = {n: (vessels[n]['inflow'] - vessels[n]['outflow']) for n in order}
        for a, b, conductance in links:
            flow = conductance * (vessels[a]['level'] - vessels[b]['level'])
            flows[a] -= flow
            flows[b] += flow
        for name in order:
            vessel = vessels[name]
            new_level = vessel['level'] + flows[name] * dt / vessel['area']
            if new_level > vessel['height']:
                if step % max(1, steps // 10) == 0 or not any(e[1] == name and e[0] == 'overflow' for e in events):
                    events.append(['overflow', name, step])
                new_level = vessel['height']
            if new_level < 0:
                if not any(e[1] == name and e[0] == 'underflow' for e in events):
                    events.append(['underflow', name, step])
                new_level = 0.0
            vessel['level'] = new_level
    final = {n: round(vessels[n]['level'], 6) for n in order}
    trends = {n: _trend(initial[n], vessels[n]['level']) for n in order}
    return dict(operation='physics/tanks', initial=initial, final=final, trends=trends,
                events=events[:64],
                note='Explicit Euler with clamped levels; overflow/underflow '
                     'events are recorded, mass beyond the clamp is discarded.')


def block(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    angle = _number(spec.get('angle_deg'), 'angle_deg')
    if not 0 <= angle <= 90:
        raise ValueError('angle_deg must be between 0 and 90.')
    friction = _number(spec.get('friction'), 'friction')
    if not 0 <= friction <= 10:
        raise ValueError('friction (mu) must be between 0 and 10.')
    width = _number(spec.get('width'), 'width', allow_zero=False)
    height = _number(spec.get('height'), 'height', allow_zero=False)
    if width <= 0 or height <= 0:
        raise ValueError('Block width and height must be positive.')
    radians = math.radians(angle)
    slides = math.tan(radians) > friction
    # Tipping: center of mass height h/2 projected downhill shifts by
    # (h/2)*tan(theta) along the base; past w/2 the block rotates over.
    tip_shift = (height / 2.0) * math.tan(radians)
    tips = tip_shift > width / 2.0
    margin_slide = friction - math.tan(radians)
    return dict(operation='physics/block', angle_deg=angle, friction=friction,
                sliding=slides, tipping=tips, stable=not (slides or tips),
                stability_margin=round(margin_slide, 6),
                tip_margin=round(width / 2.0 - tip_shift, 6))


_OPERATIONS = {'tanks': tanks, 'block': block}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'tanks')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown physics operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
