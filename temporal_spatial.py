"""Allen interval algebra and RCC-8-lite spatial relations (item 212).

Temporal composition is computed exactly by enumerating endpoint
orderings of three intervals (256 rank assignments, filtered by the
two given relations), so no hand-written 13x13 table can drift.
Spatial relations use cell sets on a bounded grid with 4-connectivity:
DC/EC/PO/TPP/NTPP/EQ and inverses, decided from set relations plus
boundary contact. Chain consistency propagates compositions along a
sequence of events until a fixpoint.
"""
import itertools

MAX_COORD = 10 ** 6
MAX_GRID = 32
ALLEN = ('before', 'meets', 'overlaps', 'starts', 'during', 'finishes', 'equals',
         'started-by', 'contains', 'finished-by', 'overlapped-by', 'met-by', 'after')
INVERSE = {'before': 'after', 'after': 'before', 'meets': 'met-by', 'met-by': 'meets',
           'overlaps': 'overlapped-by', 'overlapped-by': 'overlaps',
           'starts': 'started-by', 'started-by': 'starts',
           'during': 'contains', 'contains': 'during',
           'finishes': 'finished-by', 'finished-by': 'finishes', 'equals': 'equals'}


def _endpoint(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or abs(value) > MAX_COORD or value != value:
        raise ValueError('Endpoints must be finite numbers within bounds.')
    return value


def _interval(raw, label):
    if not (isinstance(raw, (list, tuple)) and len(raw) == 2):
        raise ValueError('%s must be a [start, end] pair.' % label)
    start, end = _endpoint(raw[0]), _endpoint(raw[1])
    if not start < end:
        raise ValueError('%s needs start < end.' % label)
    return (start, end)


def _allen_of(a, b):
    (a0, a1), (b0, b1) = a, b
    if a1 < b0:
        return 'before'
    if a1 == b0:
        return 'meets'
    if b1 < a0:
        return 'after'
    if b1 == a0:
        return 'met-by'
    if a0 < b0:
        if a1 < b1:
            return 'overlaps'
        if a1 == b1:
            return 'finishes'
        return 'contains'
    if a0 == b0:
        if a1 < b1:
            return 'starts'
        if a1 == b1:
            return 'equals'
        return 'started-by'
    # b0 < a0
    if a1 < b1:
        return 'during'
    if a1 == b1:
        return 'finished-by'
    return 'overlapped-by'


_CONFIG_CACHE = None
_COMPOSE_CACHE = {}


def _config_relations():
    """Relation triples (a-b, b-c, a-c) over every endpoint weak ordering.

    Six endpoints need up to six distinct ranks; enumerating all
    assignments once (46k, filtered) keeps composition exact without a
    hand-written composition table.
    """
    global _CONFIG_CACHE
    if _CONFIG_CACHE is None:
        out = []
        for a0, a1, b0, b1, c0, c1 in itertools.product(range(6), repeat=6):
            if a0 < a1 and b0 < b1 and c0 < c1:
                out.append((_allen_of((a0, a1), (b0, b1)),
                            _allen_of((b0, b1), (c0, c1)),
                            _allen_of((a0, a1), (c0, c1))))
        _CONFIG_CACHE = out
    return _CONFIG_CACHE


def compose(first, second):
    if first not in ALLEN or second not in ALLEN:
        raise ValueError('Relations must be Allen relations (one of %s).' % ', '.join(ALLEN))
    key = (first, second)
    if key not in _COMPOSE_CACHE:
        _COMPOSE_CACHE[key] = sorted({rac for rab, rbc, rac in _config_relations()
                                       if rab == first and rbc == second})
    return list(_COMPOSE_CACHE[key])


def _grid_region(raw, label):
    if not isinstance(raw, list) or not raw or len(raw) > MAX_GRID:
        raise ValueError('%s must be a list of 1 to %d rows.' % (label, MAX_GRID))
    width = None
    cells = set()
    for y, row in enumerate(raw):
        if not isinstance(row, str) or not row or len(row) > MAX_GRID:
            raise ValueError('%s rows must be strings of length 1 to %d.' % (label, MAX_GRID))
        if width is None:
            width = len(row)
        elif len(row) != width:
            raise ValueError('%s rows must all have the same width.' % label)
        for x, ch in enumerate(row):
            if ch not in '#.':
                raise ValueError('%s cells must be # or ..' % label)
            if ch == '#':
                cells.add((x, y))
    if not cells:
        raise ValueError('%s must contain at least one filled cell.' % label)
    return cells


def _boundary(cells):
    boundary = set()
    for x, y in cells:
        if any((x + dx, y + dy) not in cells for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
            boundary.add((x, y))
    return boundary


def _interior(cells):
    return cells - _boundary(cells)


def spatial_relation(a_cells, b_cells):
    if a_cells == b_cells:
        return 'equals'
    inter = a_cells & b_cells
    touching = any((x + dx, y + dy) in b_cells
                   for x, y in a_cells for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))) \
        and not inter
    if not inter and not touching:
        return 'disconnected'
    if not inter:
        return 'externally-connected'
    a_in_b = a_cells <= b_cells
    b_in_a = b_cells <= a_cells
    if a_in_b:
        return 'tangential-part' if _boundary(a_cells) & _boundary(b_cells) else 'non-tangential-part'
    if b_in_a:
        return 'tangential-part-inverse' if _boundary(a_cells) & _boundary(b_cells) else 'non-tangential-part-inverse'
    return 'overlaps'


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'interval_relation')
    if operation == 'interval_relation':
        a = _interval(spec.get('a'), 'a')
        b = _interval(spec.get('b'), 'b')
        return dict(operation='temporal/interval_relation', relation=_allen_of(a, b),
                    inverse=INVERSE[_allen_of(a, b)])
    if operation == 'compose':
        return dict(operation='temporal/compose', possible=compose(
            spec.get('first'), spec.get('second')))
    if operation == 'chain':
        return _chain(spec)
    if operation == 'spatial':
        a = _grid_region(spec.get('a'), 'a')
        b = _grid_region(spec.get('b'), 'b')
        return dict(operation='spatial/rcc8-lite', relation=spatial_relation(a, b),
                    a_cells=len(a), b_cells=len(b))
    raise ValueError('Unknown temporal/spatial operation: %r.' % (operation,))


def _chain(spec):
    events = spec.get('events')
    if not isinstance(events, list) or not 2 <= len(events) <= 16:
        raise ValueError('events must list 2 to 16 names.')
    names = []
    for event in events:
        if not isinstance(event, str) or not event.strip() or len(event) > 64:
            raise ValueError('Event names must be short nonempty text.')
        names.append(event.strip())
    if len(set(names)) != len(names):
        raise ValueError('Event names must be unique.')
    relations = spec.get('relations') or []
    if not isinstance(relations, list) or len(relations) != len(names) - 1:
        raise ValueError('relations must give one Allen relation per consecutive pair.')
    for rel in relations:
        if rel not in ALLEN:
            raise ValueError('Each relation must be an Allen relation.')
    n = len(names)
    possible = [[set(ALLEN) for _ in range(n)] for _ in range(n)]
    for i in range(n):
        possible[i][i] = {'equals'}
    for i, rel in enumerate(relations):
        possible[i][i + 1] = {rel}
        possible[i + 1][i] = {INVERSE[rel]}
    compose_cache = {}

    def compose_set(left, right):
        key = (frozenset(left), frozenset(right))
        if key not in compose_cache:
            out = set()
            for l in left:
                for r in right:
                    out.update(compose(l, r))
            compose_cache[key] = out
        return compose_cache[key]

    changed = True
    passes = 0
    while changed and passes < 16:
        changed = False
        passes += 1
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                refined = set(possible[i][j])
                for k in range(n):
                    if k in (i, j):
                        continue
                    refined &= compose_set(possible[i][k], possible[k][j])
                if refined != possible[i][j]:
                    if not refined:
                        return dict(operation='temporal/chain', consistent=False,
                                    conflict=[names[i], names[j]])
                    possible[i][j] = refined
                    changed = True
    return dict(operation='temporal/chain', consistent=True,
                first_last=sorted(possible[0][n - 1]),
                relations={names[i] + '->' + names[j]: sorted(possible[i][j])
                           for i in range(n) for j in range(i + 1, n)})
