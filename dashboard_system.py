"""System audit and auto-tuning actions; local owner only, never preview."""

SYSTEM_ACTIONS = frozenset(('systemAudit', 'systemTune'))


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
    def live(changes):
        if bot is None:
            return
        for change in changes:
            if change.get('key') == 'ollama_context':
                bot.cfg['ollama_context'] = change['to']
    return apply(root, live=live)
