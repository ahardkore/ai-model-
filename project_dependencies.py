"""Read declared dependencies without installing packages or running build hooks."""
import json
import tomllib


def inventory(files):
    entries=[]
    errors=[]
    truncated=False
    def add(manifest,group,values):
        nonlocal truncated
        for value in values:
            if len(entries)>=128:
                truncated=True
                break
            if not isinstance(value,str) or not value.strip():
                errors.append(dict(manifest=manifest,message='Non-text dependency declaration was ignored.'))
                continue
            entries.append(dict(manifest=manifest,group=group,specification=value[:1000]))
            if len(value)>1000:truncated=True
    for name,text in files.items():
        basename=name.rsplit('/',1)[-1]
        try:
            if basename=='requirements.txt' or (basename.startswith('requirements-') and basename.endswith('.txt')):
                add(name,'python-requirements',[line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#')])
            elif basename=='pyproject.toml':
                data=tomllib.loads(text)
                project=data.get('project',{})
                dependencies=project.get('dependencies',[])
                if not isinstance(dependencies,list):raise ValueError()
                add(name,'python-project',dependencies)
                optional=project.get('optional-dependencies',{})
                if not isinstance(optional,dict):raise ValueError()
                for group,values in optional.items():
                    if not isinstance(values,list):raise ValueError()
                    add(name,'python-extra:'+group,values)
            elif basename=='package.json':
                data=json.loads(text)
                for group in ('dependencies','devDependencies','peerDependencies','optionalDependencies'):
                    values=data.get(group,{})
                    if not isinstance(values,dict):raise ValueError()
                    add(name,group,[package+'@'+version if isinstance(version,str) else None for package,version in values.items()])
        except (ValueError,TypeError,AttributeError):
            errors.append(dict(manifest=name,message='Dependency manifest could not be fully interpreted.'))
    return dict(dependencies=entries,errors=errors[:32],limited=truncated,
                message='Declarations only. Packages, versions, licenses and compatibility were not verified; nothing was installed. Includes/URLs/options in requirements files are displayed, not followed.')
