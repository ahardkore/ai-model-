"""Solve AIMA's five-house Zebra constraint puzzle with a small finite-domain CSP.

Puzzle clues are adapted from aimacode/aima-data's zebra.cnf, licensed CC BY 4.0.
The solver uses only the standard library; it does not execute user-supplied code.
"""
from itertools import permutations

GROUPS = {
    "nation": ("Englishman", "Japanese", "Norwegian", "Spaniard", "Ukrainian"),
    "color": ("blue", "green", "ivory", "red", "yellow"),
    "pet": ("dog", "fox", "horse", "snails", "zebra"),
    "drink": ("coffee", "milk", "orange juice", "tea", "water"),
    "smoke": ("Chesterfields", "Kools", "Lucky Strike", "Old Gold", "Parliaments"),
}

# (group, item, relation, group, item): same house, adjacent, or immediately left.
CLUES = (
    ("nation", "Englishman", "=", "color", "red"),
    ("nation", "Spaniard", "=", "pet", "dog"),
    ("nation", "Ukrainian", "=", "drink", "tea"),
    ("nation", "Japanese", "=", "smoke", "Parliaments"),
    ("nation", "Norwegian", "adj", "color", "blue"),
    ("color", "green", "=", "drink", "coffee"),
    ("pet", "snails", "=", "smoke", "Old Gold"),
    ("color", "yellow", "=", "smoke", "Kools"),
    ("smoke", "Lucky Strike", "=", "drink", "orange juice"),
    ("color", "green", "right", "color", "ivory"),
    ("smoke", "Chesterfields", "adj", "pet", "fox"),
    ("smoke", "Kools", "adj", "pet", "horse"),
)
UNARY = (("nation", "Norwegian", 0), ("drink", "milk", 2))


def _solve(clues=CLUES, unary=UNARY, limit=2):
    """Return up to ``limit`` complete assignments, by arc-consistent search."""
    labels = {group: {name: i for i, name in enumerate(items)} for group, items in GROUPS.items()}
    all_domains = list(permutations(range(5)))
    initial = {group: list(all_domains) for group in GROUPS}
    for group, item, position in unary:
        idx = labels[group][item]
        initial[group] = [p for p in initial[group] if p[idx] == position]

    constraints = []
    for ga, ia, relation, gb, ib in clues:
        ai, bi = labels[ga][ia], labels[gb][ib]
        if ga == gb:
            initial[ga] = [p for p in initial[ga] if _holds(p[ai], p[bi], relation)]
        else:
            constraints.append((ga, ai, relation, gb, bi))

    neighbors = {g: set() for g in GROUPS}
    for ga, _, _, gb, _ in constraints:
        neighbors[ga].add(gb)
        neighbors[gb].add(ga)

    def compatible(a, b, relation):
        return _holds(a, b, relation)

    def propagate(domains, changed):
        queue = [(a, b) for a in changed for b in neighbors[a]]
        while queue:
            ga, gb = queue.pop()
            revised = False
            for clue_ga, ai, relation, clue_gb, bi in constraints:
                if clue_ga == ga and clue_gb == gb:
                    tests = lambda a, b, ai=ai, bi=bi, relation=relation: compatible(a[ai], b[bi], relation)
                elif clue_ga == gb and clue_gb == ga:
                    tests = lambda a, b, ai=ai, bi=bi, relation=relation: compatible(b[ai], a[bi], relation)
                else:
                    continue
                kept = [a for a in domains[ga] if any(tests(a, b) for b in domains[gb])]
                if len(kept) != len(domains[ga]):
                    domains[ga] = kept
                    revised = True
                    if not kept:
                        return False
            if revised:
                queue.extend((other, ga) for other in neighbors[ga] if other != gb)
        return True

    def search(domains, answers):
        if len(answers) >= limit or any(not d for d in domains.values()):
            return
        if all(len(d) == 1 for d in domains.values()):
            answers.append({g: d[0] for g, d in domains.items()})
            return
        group = min((g for g in GROUPS if len(domains[g]) > 1), key=lambda g: len(domains[g]))
        for candidate in domains[group]:
            branch = {g: list(d) for g, d in domains.items()}
            branch[group] = [candidate]
            if propagate(branch, {group}):
                search(branch, answers)
                if len(answers) >= limit:
                    return

    if not propagate(initial, set(GROUPS)):
        return []
    answers = []
    search(initial, answers)
    return answers


def _holds(a, b, relation):
    if relation == "=":
        return a == b
    if relation == "adj":
        return abs(a - b) == 1
    if relation == "right":
        return a == b + 1
    raise ValueError("Unknown clue relation")


def solution():
    """Return the unique house-by-house solution, or None if not unique."""
    answers = _solve(limit=2)
    if len(answers) != 1:
        return None
    answer = answers[0]
    houses = []
    for position in range(5):
        house = {}
        for group, items in GROUPS.items():
            house[group] = next(name for i, name in enumerate(items) if answer[group][i] == position)
        houses.append(house)
    return houses


def answer(text):
    """Answer supported Zebra puzzle questions; return None for everything else."""
    q = " ".join(text.casefold().strip().rstrip("?.!").split())
    if q not in {
        "/zebra", "who owns the zebra", "who owns the zebra?",
        "who drinks water", "who drinks the water", "show the zebra puzzle solution",
    }:
        return None
    houses = solution()
    if not houses:
        return "No unique solution found."
    zebra_owner = next(h["nation"] for h in houses if h["pet"] == "zebra")
    water_drinker = next(h["nation"] for h in houses if h["drink"] == "water")
    if q in {"who owns the zebra", "who owns the zebra?"}:
        return f"{zebra_owner} · Solved from the five-house Zebra clues."
    if q in {"who drinks water", "who drinks the water"}:
        return f"{water_drinker} · Solved from the five-house Zebra clues."
    rows = [
        f"House {i + 1}: {h['nation']}, {h['color']}, {h['pet']}, {h['drink']}, {h['smoke']}"
        for i, h in enumerate(houses)
    ]
    return "\n".join(rows) + f"\nZebra: {zebra_owner}; water: {water_drinker}."
