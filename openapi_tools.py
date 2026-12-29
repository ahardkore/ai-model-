"""OpenAPI consumption: bounded operation catalogs from API specifications.

Grove discovers web APIs through fixed-host research fetches, but had no
way to consume an OpenAPI/Swagger description an owner (or a research
fetch) supplies. This module parses OpenAPI 3.x JSON specifications
(YAML too when PyYAML is installed) into a bounded, deterministic
operation catalog — method, path, operationId, parameters, request-body
presence and response codes — suitable for tool-use learning and for
generating client stubs later. It performs no network calls: fetching a
spec stays with the existing governed fetchers, and calling endpoints
stays behind their SSRF rules.
"""
import json
import re

MAX_OPERATIONS=512
MAX_PATHS=2048
MAX_SPEC_BYTES=2*1024*1024
_METHODS=('get','put','post','delete','patch','options','head','trace')


def load_spec_text(text):
    """Parse OpenAPI JSON (or YAML when PyYAML is available) into a dict."""
    if not isinstance(text,str) or not text.strip():
        raise ValueError('OpenAPI specification text must be nonempty.')
    if len(text.encode('utf8'))>MAX_SPEC_BYTES:
        raise ValueError('OpenAPI specification exceeds the 2 MiB limit.')
    try:
        spec=json.loads(text)
    except RecursionError:
        raise ValueError('OpenAPI specification is nested too deeply.') from None
    except ValueError:
        try:
            import yaml
        except ImportError:
            raise ValueError('OpenAPI YAML requires PyYAML; submit the spec as JSON.') from None
        try:
            spec=yaml.safe_load(text)
        except Exception:
            raise ValueError('OpenAPI specification is neither valid JSON nor valid YAML.') from None
    if not isinstance(spec,dict):
        raise ValueError('OpenAPI specification must be a JSON object.')
    return spec


def _param_type(param):
    schema=param.get('schema') if isinstance(param,dict) else None
    if isinstance(schema,dict) and isinstance(schema.get('type'),str):
        return schema['type'][:40]
    return None


def extract_operations(spec):
    """Return Grove's bounded operation catalog for an OpenAPI 3.x spec."""
    if not isinstance(spec,dict):
        raise ValueError('OpenAPI specification must be a JSON object.')
    version=spec.get('openapi')
    if not isinstance(version,str) or not version.startswith('3.'):
        raise ValueError('Only OpenAPI 3.x specifications are supported.')
    paths=spec.get('paths')
    if not isinstance(paths,dict):
        raise ValueError('OpenAPI specification has no paths object.')
    if len(paths)>MAX_PATHS:
        raise ValueError('OpenAPI specification paths exceed the catalog limit.')
    info=spec.get('info') if isinstance(spec.get('info'),dict) else {}
    servers=spec.get('servers') if isinstance(spec.get('servers'),list) else []
    server_url=''
    if servers and isinstance(servers[0],dict):
        server_url=str(servers[0].get('url',''))[:200]
    operations=[]
    seen_ids=set()
    duplicates=0
    truncated=False
    for path in sorted(paths, key=str):
        if not isinstance(path,str) or not path.startswith('/'):
            continue
        item=paths[path]
        if not isinstance(item,dict):
            continue
        path_params=item.get('parameters') if isinstance(item.get('parameters'),list) else []
        for method in _METHODS:
            operation=item.get(method)
            if not isinstance(operation,dict):
                continue
            if len(operations)>=MAX_OPERATIONS:
                truncated=True
                break
            operation_id=operation.get('operationId')
            if not isinstance(operation_id,str) or not operation_id.strip():
                operation_id=method+'_'+re.sub(r'[^A-Za-z0-9]+','_',path).strip('_')
            base_id=operation_id[:200]
            if base_id in seen_ids:
                duplicates+=1
                operation_id=base_id+'__'+str(duplicates)
            else:
                operation_id=base_id
            seen_ids.add(operation_id)
            params=[]
            op_params=operation.get('parameters') if isinstance(operation.get('parameters'),list) else []
            for param in path_params+op_params:
                if not isinstance(param,dict) or not isinstance(param.get('name'),str):
                    continue
                params.append(dict(name=param['name'][:100],
                                   location=str(param.get('in',''))[:40],
                                   required=param.get('required') is True,
                                   type=_param_type(param)))
                if len(params)>=64:
                    break
            responses=operation.get('responses') if isinstance(operation.get('responses'),dict) else {}
            operations.append(dict(
                method=method.upper(),path=path[:300],operation_id=operation_id,
                summary=str(operation.get('summary') or operation.get('description') or '')[:200],
                parameters=params,
                has_request_body=isinstance(operation.get('requestBody'),dict),
                responses=sorted(str(code)[:20] for code in responses)[:16],
                tags=[str(tag)[:60] for tag in operation.get('tags') or [][:8]]
                if isinstance(operation.get('tags'),list) else []))
        if truncated:
            break
    return dict(tool='openapi',operation='extract',openapi=version[:20],
                title=str(info.get('title',''))[:200],version=str(info.get('version',''))[:100],
                server_url=server_url,operations=operations,count=len(operations),
                truncated=truncated,duplicate_operation_ids=duplicates,
                limitations=['Catalog extraction only; no endpoints were called.',
                             'Endpoint invocation stays behind Grove web-access SSRF rules.'])
