"""Bounded evolutionary search over Grove tuning knobs (audit #166).

``evolve`` runs a small seeded (mu+lambda)-style evolution — tournament
selection, uniform crossover, mutation, elitism — under hard budgets
(population, generations, evaluations, wall-clock). It is *proposal-only*:
nothing here writes settings or applies anything. The returned proposal
carries the full evaluation ledger, the base genome's score for honest
``improved_vs_base`` accounting, and a sensitivity audit: genes whose
variation never changed fitness (e.g. ``ollama_context`` under the
deterministic benchmark, which cannot observe it) are flagged
``insensitive`` and reset to their base values, so drift is never dressed
up as a finding. Applying a finding stays behind the existing gates
(owner settings / ``systemTune``).

Fitness seats on the consumer that actually uses the knob: for
``benchmark_repetitions`` the adapter below probes the deterministic
benchmark suite once, then scores candidates by bootstrap stability of
the median-of-R estimate (what ``autonomy_runtime.repeated`` consumes)
minus sampling cost. All adaptation is per-host measurement, never a
shipped constant.
"""
import math
import random
import statistics
import time

DEFAULT_SEED = 20261229


def _clamp_value(spec, value):
    if spec['kind'] == 'choice':
        values = spec['values']
        if value in values:
            return value
        if all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in values) \
                and isinstance(value, (int, float)) and not isinstance(value, bool):
            return min(values, key=lambda item: abs(item - value))
        return values[0]
    number = int(round(float(value)))
    return max(spec['low'], min(spec['high'], number))


def _clamp(genome, genes):
    out = {}
    for spec in genes:
        name = spec['name']
        if name in genome:
            out[name] = _clamp_value(spec, genome[name])
        else:
            out[name] = spec['values'][0] if spec['kind'] == 'choice' else spec['low']
    return out


def _mutate(spec, value, rng):
    if spec['kind'] == 'choice':
        values = spec['values']
        if len(values) < 2:
            return value
        return rng.choice([item for item in values if item != value])
    span = max(1, (spec['high'] - spec['low']) // 8)
    return _clamp_value(spec, value + rng.choice((-2, -1, 1, 2)) * span)


def _finite(score):
    return score if isinstance(score, float) and math.isfinite(score) else None


def evolve(fitness, genes, *, base, seed=DEFAULT_SEED, population_size=8,
           generations=6, max_evaluations=64, time_budget_seconds=20.0,
           clock=time.monotonic, tournament_size=3):
    """Evolve ``genome`` dicts against ``fitness`` (higher is better).

    Returns a proposal dict; never applies anything. ``base`` is always
    evaluated first so improvement is measured, not asserted.
    """
    rng = random.Random(seed)
    base = _clamp(dict(base), genes)
    population_size = max(2, int(population_size))
    generations = max(0, int(generations))
    max_evaluations = max(1, int(max_evaluations))
    deadline = clock() + max(0.0, float(time_budget_seconds))
    ledger = []
    evaluations = 0

    def evaluate(genome, generation):
        nonlocal evaluations
        genome = _clamp(genome, genes)
        try:
            score = float(fitness(dict(genome)))
            if not math.isfinite(score):
                score = float('-inf')
        except Exception as exc:  # a broken candidate is a bad candidate, not a crash
            score = float('-inf')
            ledger.append(dict(genome=dict(genome), score=None, generation=generation,
                               error='%s: %s' % (type(exc).__name__, exc)[:200]))
            evaluations += 1
            return genome, score
        evaluations += 1
        ledger.append(dict(genome=dict(genome), score=_finite(score), generation=generation))
        return genome, score

    def over_budget():
        return evaluations >= max_evaluations or clock() >= deadline

    population = [evaluate(base, 0)]
    # Initial population: base plus perturbations (seeded).
    while len(population) < population_size and not over_budget():
        child = dict(base)
        for spec in genes:
            if rng.random() < 0.7:
                child[spec['name']] = _mutate(spec, child[spec['name']], rng)
        population.append(evaluate(child, 0))
    base_score = population[0][1] if population else float('-inf')
    best_genome, best_score = max(population, key=lambda row: row[1]) if population else (dict(base), float('-inf'))
    generations_run = 0
    for generation in range(1, generations + 1):
        if over_budget():
            break
        generations_run = generation
        scored = sorted(population, key=lambda row: row[1], reverse=True)
        next_population = [scored[0]]  # elitism: the champion survives unmutated
        while len(next_population) < population_size and not over_budget():
            def tournament(scored=scored):
                pool = rng.sample(scored, min(tournament_size, len(scored)))
                return max(pool, key=lambda row: row[1])[0]
            parent_a, parent_b = tournament(), tournament()
            child = {}
            for spec in genes:
                name = spec['name']
                child[name] = parent_a[name] if rng.random() < 0.5 else parent_b[name]
                if rng.random() < 0.3:
                    child[name] = _mutate(spec, child[name], rng)
            evaluated = evaluate(child, generation)
            next_population.append(evaluated)
            if evaluated[1] > best_score:
                best_genome, best_score = evaluated
        population = next_population
        if scored and scored[0][1] > best_score:
            best_genome, best_score = scored[0]

    # Sensitivity audit: vary one gene at a time on the champion; genes that
    # never move fitness are insensitive and reset to base in the proposal.
    insensitive = []
    probe_points = {}
    for spec in genes:
        name = spec['name']
        if spec['kind'] == 'choice':
            alternatives = [item for item in spec['values'] if item != best_genome[name]][:3]
        else:
            alternatives = sorted({spec['low'], spec['high'], best_genome[name]})
            alternatives = [item for item in alternatives if item != best_genome[name]][:2]
        if not alternatives:
            insensitive.append(name)
            continue
        scores = [best_score]
        for alternative in alternatives:
            if clock() >= deadline:
                break
            probe = dict(best_genome)
            probe[name] = alternative
            _genome, score = evaluate(probe, 'sensitivity')
            scores.append(score)
        probe_points[name] = scores
        finite = [score for score in scores if math.isfinite(score)]
        if not finite or max(finite) - min(finite) < 1e-9:
            insensitive.append(name)
    proposal_genome = dict(best_genome)
    for name in insensitive:
        proposal_genome[name] = base[name]
    return dict(
        tool='evo_tuning', operation='evolve', seed=seed,
        best=proposal_genome, best_raw=dict(best_genome),
        best_score=_finite(best_score), base=dict(base), base_score=_finite(base_score),
        improved_vs_base=bool(math.isfinite(best_score) and math.isfinite(base_score)
                              and best_score > base_score + 1e-9),
        insensitive=insensitive,
        evaluations=evaluations, generations_run=generations_run,
        ledger=ledger,
        limits=dict(population_size=population_size, generations=generations,
                    max_evaluations=max_evaluations, time_budget_seconds=float(time_budget_seconds)),
        note='Proposal only: nothing was applied. Fitness is measured on this host; '
             'review the ledger, then apply via Conversation settings or systemTune.')


def tuning_genes():
    """The searchable knob registry (bounds mirror the consumers' own rules)."""
    return [
        {'name': 'benchmark_repetitions', 'kind': 'int', 'low': 2, 'high': 5},
        {'name': 'ollama_context', 'kind': 'choice',
         'values': [2048, 4096, 8192, 16384, 32768]},
    ]


def _benchmark_measure():
    import growth_benchmark
    started = time.monotonic()
    report = growth_benchmark.run()
    return (report.get('failed', 1) == 0, time.monotonic() - started)


class BenchmarkFitness:
    """Probe-based fitness for the repetitions knob (see module docstring).

    Probes the deterministic suite ``probe_runs`` times once, then scores
    candidates purely from the probe: bootstrap the median-of-R timing
    estimate, reward its stability, charge R x mean run cost, and penalize
    a non-green probe uniformly. ``ollama_context`` is intentionally not
    read here — the deterministic suite cannot observe it, and the
    sensitivity audit will flag the gene insensitive rather than invent
    a signal.
    """

    def __init__(self, probe_runs=9, measure=None, trials=64):
        self._measure = measure or _benchmark_measure
        runs = max(3, int(probe_runs))
        self.probe = [self._measure() for _ in range(runs)]
        self._trials = max(8, int(trials))
        passed = [bool(row[0]) for row in self.probe]
        self.pass_rate = sum(passed) / len(passed) if passed else 0.0
        self.healthy = self.pass_rate == 1.0
        times = [max(0.0, float(row[1])) for row in self.probe]
        self._mean = statistics.fmean(times) if times else 0.0
        self._median = statistics.median(times) if times else 0.0

    def __call__(self, genome):
        try:
            reps = int(genome.get('benchmark_repetitions', 3))
        except (TypeError, ValueError):
            reps = 3
        reps = max(1, min(32, reps))
        rng = random.Random(97531)
        medians = []
        size = len(self.probe)
        for _ in range(self._trials):
            sample = [self.probe[rng.randrange(size)][1] for _ in range(reps)]
            medians.append(statistics.median(sample))
        medians.sort()
        q1 = medians[len(medians) // 4]
        q3 = medians[(3 * len(medians)) // 4]
        spread = (q3 - q1) / self._median if self._median > 0 else 0.0
        stability = max(0.0, min(1.0, 1.0 - spread))
        cost = reps * self._mean
        return 100.0 * stability - cost - 1000.0 * (1.0 - self.pass_rate)
