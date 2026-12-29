"""System audit and auto-tuning actions; local owner only, never preview."""

SYSTEM_ACTIONS = frozenset(('systemAudit', 'systemTune', 'evoTune'))


def handle_system(req, root, bot, preview):
    action = req['action']
    if action not in SYSTEM_ACTIONS:
        raise ValueError('Unknown system action.')
    if preview:
        raise ValueError('System audit and tuning are local-only in shared preview.')
    from system_tuning import apply, audit, current_parameters, recommend
    if action == 'systemAudit':
        import user_settings
        files = user_settings.load_all(root)
        sensed = audit(root)
        return dict(audit=sensed,
                    pending_changes=recommend(sensed, files['settings']['data'], files['improvement']['data']),
                    current=current_parameters(root),
                    recommendations=sensed.get('recommendations'))
    if action == 'evoTune':
        # Proposal-only evolutionary search over the tuning knobs (see
        # evo_tuning). Nothing is applied here: the owner reviews the
        # ledger and applies a finding via settings or systemTune.
        import evo_tuning
        import user_settings
        files = user_settings.load_all(root)
        sensed = audit(root)
        current = current_parameters(root)
        ctx = current.get('ollama_context')
        reps = current.get('benchmark_repetitions')
        base = {'benchmark_repetitions': reps if type(reps) is int else 3,
                'ollama_context': ctx if type(ctx) is int else 8192}
        fitness = evo_tuning.BenchmarkFitness(probe_runs=5)
        proposal = evo_tuning.evolve(fitness, evo_tuning.tuning_genes(), base=base)
        proposal['recommended'] = {change['key']: change['to'] for change in
                                   recommend(sensed, files['settings']['data'], files['improvement']['data'])}
        proposal['probe'] = dict(runs=len(fitness.probe), healthy=fitness.healthy,
                                 pass_rate=round(fitness.pass_rate, 3))
        return proposal
    def live(changes):
        if bot is None:
            return
        for change in changes:
            if change.get('key') == 'ollama_context':
                bot.cfg['ollama_context'] = change['to']
    return apply(root, live=live)
