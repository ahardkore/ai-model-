"""Read-only, bounded autonomous experiment snapshot for the local dashboard."""
import json
from pathlib import Path


def snapshot(root, preview=False):
    if preview:
        return dict(state='disabled', events=[], message='Local experiment activity is unavailable in shared preview.')
    from autonomy_control import read_control
    control=read_control(Path(root)/'improvement')
    from worker_monitor import monitor_status
    monitor=monitor_status(Path(root)/'improvement')
    path=Path(root)/'improvement'/'latest.json'
    try:
        with path.open('rb') as stream:
            raw=stream.read(1024*1024+1)
        if len(raw)>1024*1024:
            raise ValueError('Oversized activity report')
        data=json.loads(raw)
        if not isinstance(data,dict):
            raise ValueError('Invalid activity report')
        # Explicit display fields only, never arbitrary files/paths from a query.
        fields=('state','day','started','finished','current_step','goal','workspace',
                'current_summary','changed','comparison','selection_reasons','error','events','host','deployment')
        result={key:data[key] for key in fields if key in data}
        events=result.get('events',[])
        result['events']=events[-80:] if isinstance(events,list) else []
        result['owner_control']=control
        result['monitor']=monitor
        return result
    except FileNotFoundError:
        return dict(state='not_started', owner_control=control, monitor=monitor, events=[], message='No autonomous experiment has run yet. Configure a coding model and isolated runner, then manage idle goals in local Settings.')
    except (OSError, ValueError):
        return dict(state='unavailable', owner_control=control, monitor=monitor, events=[], message='Activity report is temporarily unreadable. Refresh to retry.')
