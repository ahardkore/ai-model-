"""Read-only autonomy diagnostics; no model, network, Docker execution or service changes."""
import json
from pathlib import Path

from autonomy_policy import estimate, scope, task_policy


def doctor(source, config, state):
    source, config, state = Path(source), Path(config), Path(state)
    result = dict(offline=True, config=str(config), tasks=[], runner=None, model=None, ready=False)
    try:
        plan = json.loads(config.read_text(encoding='utf8'))
        if not isinstance(plan,dict):raise ValueError('improvement.json must contain an object.')
        from daily_improvement import validate_plan
        tasks = validate_plan(plan)
        result['configuration'] = 'valid'
    except (OSError, ValueError, TypeError) as error:
        result.update(configuration='invalid', error=str(error)[:300])
        return result
    from autonomy_runtime import coding_model, model_for_task, model_settings
    from improvement_planner import host_profile
    settings={}
    try:
        settings = model_settings(source, state.parent)
        configured = settings.get('models', {})
        model = plan.get('model')
        result['model'] = dict(configured=bool(model and coding_model(model,configured)), name=model,
                               routing=bool(plan.get('routing_models')), note='No model was started or downloaded.')
    except (OSError, ValueError) as error:
        result['model'] = dict(configured=False, note=str(error)[:240])
    from code_runner import available
    ready, detail = available()
    result['runner'] = dict(available=ready, detail=detail, note='Read-only availability check; Docker was not invoked.')
    for task in tasks:
        kind, mode = task_policy(task)
        item = dict(goal=task['goal'][:200], task_type=kind, test_mode=mode, scope=scope(source, task), estimate=estimate(task, plan))
        try:
            item['model']=model_for_task(plan,task,settings.get('models',{}),available_memory=host_profile(source).get('memory_available_bytes'),context=settings.get('ollama_context',8192))
        except (OSError,ValueError) as error:
            item['model_error']=str(error)[:300]
        result['tasks'].append(item)
    result['ready'] = all(item['scope']['ready'] and bool(item.get('model')) for item in result['tasks']) and (ready or all(item['test_mode']=='static' for item in result['tasks']))
    return result
