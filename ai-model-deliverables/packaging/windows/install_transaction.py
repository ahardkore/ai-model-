"""Windows installer runtime snapshot/restore. Standard library only.

A failed restore retains the complete snapshot for manual recovery. Grove must
be stopped while installing/restoring; this is not a live-database backup tool.
"""
import argparse
import json
import os
from pathlib import Path
import shutil

NAMES=('app','python','browsers','Grove.cmd')


def snapshot(root,backup):
    root=Path(root);backup=Path(backup)
    if backup.exists():raise RuntimeError('Pending rollback snapshot exists: '+str(backup))
    required=sum(p.stat().st_size for name in NAMES for p in ([root/name] if (root/name).is_file() else (root/name).rglob('*')) if p.is_file())
    if shutil.disk_usage(root).free < required+4*1024**3:
        raise RuntimeError('Insufficient space: need old runtime backup plus 4 GiB')
    backup.mkdir(parents=True)
    names=[]
    for name in NAMES:
        source=root/name
        if source.is_dir():shutil.copytree(source,backup/name)
        elif source.is_file():shutil.copy2(source,backup/name)
        else:continue
        names.append(name)
    # Marker is written only after a complete snapshot; never restore partial copies.
    (backup/'complete.json').write_text(json.dumps(names),encoding='utf8')
    print('Rollback snapshot ready:',backup)


def restore(root,backup):
    root=Path(root);backup=Path(backup)
    names=json.loads((backup/'complete.json').read_text(encoding='utf8'))
    if not isinstance(names,list) or any(name not in NAMES for name in names):raise ValueError('Invalid snapshot manifest')
    # Do not remove any live files until all snapshot members are present.
    if any(not (backup/name).exists() for name in names):raise RuntimeError('Incomplete snapshot')
    for name in NAMES:
        target=root/name
        if target.is_dir():shutil.rmtree(target)
        elif target.exists():target.unlink()
        if name in names:
            source=backup/name
            if source.is_dir():shutil.copytree(source,target)
            else:shutil.copy2(source,target)
    print('Previous runtime restored. Snapshot retained:',backup)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['snapshot','restore'])
    parser.add_argument('root');parser.add_argument('backup')
    args=parser.parse_args()
    (snapshot if args.action=='snapshot' else restore)(args.root,args.backup)
