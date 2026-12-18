import hashlib,json,sys
from pathlib import Path
from convert import export

root=Path(sys.argv[1])
out=Path('releases/v0.4'); out.mkdir(parents=True,exist_ok=True)
summary=[]
for name in ('nano','micro','lite','standard','plus','distilled','lite-q4'):
    src=root/name.split('-')[0]
    model=Path('models')/f'Grove-{name.title()}-v0.4.grove'
    with model.open('xb') as stream:
        export(src/'best.npz',stream,name.endswith('q4'))
    data=json.loads((src/'training.json').read_text())
    for key in ['train','validation','output','teacher']:
        if data['config'].get(key): data['config'][key]=Path(data['config'][key]).name
    summary.append(dict(file=model.name,sha256=hashlib.sha256(model.read_bytes()).hexdigest(),bytes=model.stat().st_size,training=data))
(out/'manifest.json').write_text(json.dumps(summary,indent=2)+'\n')
