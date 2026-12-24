"""Bounded, read-only experiment memory and evidence-based daily briefings."""
from datetime import datetime, timezone
import json
from pathlib import Path

from improvement_planner import read_history


def search(root, query='', limit=20):
    """Search recorded goals/outcomes, not source, prompts, or conversation text."""
    if not isinstance(query, str) or len(query) > 200:
        raise ValueError('Search must be text up to 200 characters')
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Search limit must be 1–100')
    words = query.casefold().split()
    results = []
    for row in read_history(root):
        summary = {key: row[key] for key in
                   ('day', 'started', 'finished', 'owner_goal', 'task_id', 'goal', 'state',
                    'changed', 'comparison', 'deployment','implementation_plan','approach_digest') if key in row}
        text = json.dumps(summary, ensure_ascii=False).casefold()
        if all(word in text for word in words):
            results.append(summary)
            if len(results) >= limit:
                break
    return results


def briefing(root, day=None):
    day = day or datetime.now(timezone.utc).date().isoformat()
    history = read_history(root)
    from autonomy_store import Store
    from worker_monitor import snapshot,monitor_status
    from growth_benchmark import status
    from autonomy_proposals import public
    store=Store(root,readonly=True)
    reviews={row['id']:row for row in store.rows('owner-review',100)}
    def unresolved(row):
        identifier=Path(row.get('workspace','')).parent.name
        return identifier not in reviews
    today = [row for row in history if row['day'] == day]
    goals = {}
    for row in history:
        identifier = row.get('owner_goal')
        if not identifier:
            continue
        progress = goals.setdefault(identifier, dict(attempts=0, latest_state=row.get('state'),
                                                    latest_day=row['day'], candidates=0))
        progress['attempts'] += 1
        progress['candidates'] += row.get('state') == 'awaiting_review' and unresolved(row)
    counts = {}
    for row in today:
        state = row.get('state', 'unknown')
        counts[state] = counts.get(state, 0)+1
    approvals = [dict(day=row['day'],experiment_id=Path(row.get('workspace','')).parent.name, goal=row.get('goal'), state=row.get('state'),
                      changed=row.get('changed', [])) for row in history
                 if row.get('state') in ('awaiting_review', 'needs_permission','review_changes_requested') and unresolved(row)]
    seconds = sum(max(0, row.get('baseline_seconds', 0))+max(0, row.get('candidate_total_seconds', 0))
                  for row in today
                  if type(row.get('baseline_seconds', 0)) in (int, float)
                  and type(row.get('candidate_total_seconds', 0)) in (int, float))
    priorities=[]
    try:
        with (Path(root)/'backlog.json').open('rb') as stream:raw=stream.read(1048577)
        if len(raw)<=1048576:
            backlog=json.loads(raw)
            priorities=[{key:item[key] for key in ('task_id','goal','score','reasons') if key in item}
                        for item in backlog.get('tasks',[])[:10]]
    except (OSError,ValueError,TypeError,AttributeError):
        pass
    return dict(day=day, experiments=len(today), outcomes=counts, goals=goals,
                pending_review=approvals[:30], recorded_test_seconds=seconds,
                resource_reservations=store.get('budget',day) or {},
                monitor=monitor_status(root), workers=snapshot(store), regression_tasks=store.rows('regression',30),
                unresolved_jobs=store.pending_dispatches(limit=100),
                owner_reviews=list(reviews.values())[:30],
                proposals=[public(row) for row in store.rows('proposal',30)], growth=status(root),
                scheduled_maintenance=store.rows('maintenance',30),
                resource_note='Test wall time plus conservative daily operation-time/model-call reservations. Storage is checked between operations; not CPU-time accounting or a filesystem quota.',
                evidence_note='Bounded to the latest 100 readable reports. Attempts and passing tests do not establish goal completion.',
                next_priorities=priorities,
                priority_guidance='Review pending candidates; investigate recorded failures before repeating unchanged approaches. Priority list is the last planner snapshot, not a fresh admission decision.',
                deployment='requires human approval')


def scheduler_status(root):
    try:
        with (Path(root)/'idle-scheduler.json').open('rb') as stream:
            data = json.loads(stream.read(8193))
        if not isinstance(data, dict):
            raise ValueError('Invalid scheduler status')
        return {key: data[key] for key in ('day', 'state', 'runs', 'launched') if key in data}
    except (OSError, ValueError, TypeError):
        return dict(state='not_started')
