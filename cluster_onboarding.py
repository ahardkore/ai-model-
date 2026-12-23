"""Local dashboard onboarding; private enrollment data never enters a model."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory


def enroll(data, root, home):
    from cluster_setup import import_worker, configure_plan
    if not isinstance(data,dict) or not isinstance(data.get('enrollment'),str):
        raise ValueError('Select a private worker enrollment JSON file')
    raw=data['enrollment']
    if len(raw.encode())>16384:raise ValueError('Enrollment file exceeds 16 KiB')
    model=data.get('worker_model','')
    tests=data.get('use_tests',False)
    if not isinstance(model,str) or len(model)>200 or type(tests) is not bool:
        raise ValueError('Invalid worker options')
    # Validate requested routing against public fields in this enrollment.
    artifact=json.loads(raw)
    if not isinstance(artifact,dict):raise ValueError('Invalid enrollment')
    models=artifact.get('models',[])
    if model and (not isinstance(models,list) or model not in models):
        raise ValueError('Select a model advertised by this enrollment')
    if tests and artifact.get('test_image_configured') is not True:
        raise ValueError('This enrollment did not configure a test image')
    root=Path(root)
    plan=root/'improvement.json'
    if model or tests:
        # Validate before enrolling; never quietly replace an unrelated plan.
        existing=json.loads(plan.read_text())
        if not isinstance(existing,dict) or not isinstance(existing.get('tasks'),list):
            raise ValueError('The existing improvement plan is invalid')
    with TemporaryDirectory(prefix='grove-enroll-') as folder:
        path=Path(folder)/'join.json';path.write_text(raw);path.chmod(0o600)
        name=import_worker(path,root/'cluster.json',home)
    if model or tests:configure_plan(plan,root/'cluster.json',model or None,tests)
    return dict(worker=name,message='Worker registered'+(' and remote work configured.' if model or tests else '.')+
                ' No job was started. The daily timer was not enabled.')
