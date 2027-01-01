"""Read-only, bounded autonomous experiment snapshot for the local dashboard."""
import json
from pathlib import Path


def snapshot(root, preview=False):
    try:
        import pi_zero as _pi_zero
        zero_w = _pi_zero.enabled()
    except Exception:
        zero_w = False
    if preview:
        return dict(state='disabled', events=[], zero_w=zero_w, message='Local experiment activity is unavailable in shared preview.')
    from autonomy_control import read_control
    control=read_control(Path(root)/'improvement')
    from worker_monitor import monitor_status
    monitor=monitor_status(Path(root)/'improvement')
    from growth_benchmark import status
    from autonomy_briefing import scheduler_status
    growth=status(Path(root)/'improvement')
    scheduler=scheduler_status(Path(root)/'improvement')
    from skill_growth import snapshot as skill_snapshot
    try:skills=skill_snapshot(Path(root)/'improvement')
    except (OSError,ValueError,TypeError):skills=dict(unavailable=True)
    try:
        from grove_doctor import dashboard_summary
        doctor=dashboard_summary()
    except Exception:
        doctor=dict(payload_complete=True,payload_missing=[],recommendations=[])
    try:
        from inbox import public as inbox_public
        inbox_data=inbox_public(Path(root))
    except Exception:
        inbox_data=dict(items=[], unread=0)
    try:
        from self_state import public as self_public
        from self_repair import diagnose as repair_diagnose
        self_data=self_public(Path(root))
        self_data['repairs']=repair_diagnose(Path(root))
        from subconscious import public_status as subconscious_public
        self_data['subconscious']=subconscious_public(Path(root))
        from drives import public as drives_public
        self_data['drives']=drives_public(Path(root))
        from self_repair import coherence_report
        self_data['coherence']=coherence_report(Path(root))
    except Exception:
        self_data=dict(exists=False, updated_at='', identity='', commitments=[], commitments_open=0, threads=[], dispositions=[], goals=[], episodes_count=0, repairs=[], subconscious=dict(enabled=False, configured=False, tag='', source='', available=[], last_status='', last_at=0), drives=dict(care=0.5, completion=0.5, curiosity=0.5, coherence=0.5, updated_at=''), coherence=dict(status='unknown', issues=[], identity_custom=False, commitments_open=0, commitments_closed=0, threads=0, goals_active=0, episodes=0))
    path=Path(root)/'improvement'/'latest.json'
    try:
        if path.is_symlink():
            raise ValueError('Activity report must not be a symlink')
        with path.open('rb') as stream:
            raw=stream.read(1024*1024+1)
        if len(raw)>1024*1024:
            raise ValueError('Oversized activity report')
        data=json.loads(raw)
        if not isinstance(data,dict):
            raise ValueError('Invalid activity report')
        from progress_summary import normalize_yield
        data = normalize_yield(data)
        # Explicit display fields only, never arbitrary files/paths from a query.
        fields=('state','day','experiment_id','started','finished','current_step','goal','workspace','model','task_kind','model_profile',
                'recovered_at','source_changed_during_run','message','stop_reason','current_summary','changed','comparison',
                'selection_reasons','error','events','host','deployment','proposal')
        result={key:data[key] for key in fields if key in data}
        from autonomy_evidence import public_fields
        result.update(public_fields(data))
        from autonomy_skills import public_decision
        decision=public_decision(data.get('decision'))
        if decision:
            result['decision']=decision
        for field, limit in (('model',200),('task_kind',60),('recovered_at',80),('message',300),('stop_reason',60)):
            if field in result:
                if not isinstance(result[field],str):
                    result.pop(field)
                else:
                    result[field]=result[field][:limit]
        if 'source_changed_during_run' in result and type(result['source_changed_during_run']) is not bool:
            result.pop('source_changed_during_run')
        profile=result.get('model_profile')
        if isinstance(profile,dict):
            clean={key:profile[key] for key in ('min_memory_bytes','context_tokens') if type(profile.get(key)) is int and 0 < profile[key] <= 2**50}
            if profile.get('coding') in ('limited','general','specialized'):
                clean['coding']=profile['coding']
            if type(profile.get('autonomy_coding')) is bool:
                clean['autonomy_coding']=profile['autonomy_coding']
            if clean:
                result['model_profile']=clean
            else:
                result.pop('model_profile',None)
        else:
            result.pop('model_profile',None)
        events=result.get('events',[])
        result['events']=events[-80:] if isinstance(events,list) else []
        result['owner_control']=control
        result['monitor']=monitor
        result['growth']=growth
        result['scheduler']=scheduler
        result['skills']=skills
        result['zero_w']=zero_w
        result['doctor']=doctor
        result['inbox']=inbox_data
        result['self_state']=self_data
        if result.get('state') == 'running' and (path.parent/'active.lock').exists():
            import file_locks as fcntl
            try:
                if (path.parent/'active.lock').is_symlink():
                    raise OSError('Unsafe experiment lock')
                with (path.parent/'active.lock').open('a') as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result.update(state='interrupted', message='The previous experiment no longer holds its active lock. Its recorded evidence is retained; inspect it before rerunning.')
            except BlockingIOError:
                pass
            except OSError:
                result['message'] = 'The experiment lock is unreadable; live status cannot be confirmed.'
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
        return dict(state='not_started', owner_control=control, monitor=monitor, growth=growth, scheduler=scheduler, skills=skills, zero_w=zero_w, doctor=doctor, inbox=inbox_data, self_state=self_data, events=[], message='No autonomous experiment has run yet. Configure a coding model and isolated runner, then manage idle goals in local Settings.')
    except (OSError, ValueError):
        return dict(state='unavailable', owner_control=control, monitor=monitor, growth=growth, scheduler=scheduler, skills=skills, zero_w=zero_w, doctor=doctor, inbox=inbox_data, self_state=self_data, events=[], message='Activity report is temporarily unreadable. Refresh to retry.')
