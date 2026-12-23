"""Host-side owner controls. Model output never changes this state.

Pause is cooperative: operations already in progress can finish. It is not an
OS sandbox or a guarantee of universal model obedience.
"""
from datetime import datetime, timezone
import file_locks as fcntl
import json
import os
from pathlib import Path
import tempfile


class OwnerPaused(ValueError):
    pass


def read_control(root):
    try:
        with (Path(root)/'owner-control.json').open('rb') as stream:
            raw=stream.read(8193)
        if len(raw)>8192:
            raise ValueError('Oversized owner control')
        data=json.loads(raw)
        if (not isinstance(data,dict) or type(data.get('paused')) is not bool
                or not isinstance(data.get('instruction',''),str)):
            raise ValueError('Invalid owner control')
        return data
    except FileNotFoundError:
        return dict(paused=False,instruction='')
    except (OSError,ValueError):
        return dict(paused=True,instruction='',error='Owner control is unreadable; set Pause or Resume explicitly to recover.')


def update_control(root, *, paused=None, instruction=None):
    if paused is not None and type(paused) is not bool:
        raise ValueError('paused must be true or false')
    if instruction is not None and (not isinstance(instruction,str) or len(instruction)>1500):
        raise ValueError('Use an instruction up to 1500 characters')
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    root.chmod(0o700)
    with (root/'owner-control.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        data=read_control(root)
        if paused is not None:
            data['paused']=paused
            data.pop('error',None)
        if instruction is not None:
            data['instruction']=instruction
        data['updated']=datetime.now(timezone.utc).isoformat()
        fd,name=tempfile.mkstemp(dir=root,prefix='.owner-control-')
        try:
            with os.fdopen(fd,'w') as stream:
                json.dump(data,stream)
                stream.flush();os.fsync(stream.fileno())
            os.replace(name,root/'owner-control.json')
        finally:
            Path(name).unlink(missing_ok=True)
        return data


def checkpoint(root):
    data=read_control(root)
    if data['paused']:
        raise OwnerPaused('Paused by owner; no further autonomous step was started.')
    from idle_autonomy import idle_checkpoint
    idle_checkpoint(root)
    return data
