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
    from growth_benchmark import status
    growth=status(Path(root)/'improvement')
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
        fields=('state','day','experiment_id','started','finished','current_step','goal','workspace',
                'current_summary','changed','comparison','selection_reasons','error','events','host','deployment','proposal')
        result={key:data[key] for key in fields if key in data}
        events=result.get('events',[])
        result['events']=events[-80:] if isinstance(events,list) else []
        result['owner_control']=control
        result['monitor']=monitor
        result['growth']=growth
        from autonomy_proposals import ID, public
        from autonomy_store import Store
        identifier=result.get('experiment_id') or Path(str(result.get('workspace',''))).parent.name
        if isinstance(identifier,str) and ID.fullmatch(identifier):
            result['experiment_id']=identifier
            try:
                receipt=Store(Path(root)/'improvement',readonly=True).get('proposal',identifier)
                if receipt:
                    result['proposal']=public(receipt)
            except (OSError,ValueError):
                pass
        if isinstance(result.get('proposal'),dict):
            result['proposal']=public(result['proposal'])
        return result
    except FileNotFoundError:
        return dict(state='not_started', owner_control=control, monitor=monitor, growth=growth, events=[], message='No autonomous experiment has run yet. Configure a coding model and isolated runner, then manage idle goals in local Settings.')
    except (OSError, ValueError):
        return dict(state='unavailable', owner_control=control, monitor=monitor, growth=growth, events=[], message='Activity report is temporarily unreadable. Refresh to retry.')
