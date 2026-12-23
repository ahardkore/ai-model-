"""Small authored coding rubrics and deterministic, advisory source inspection.

No generated code is imported/executed. Findings are heuristics, not a grade,
security assessment, coverage measurement, or claim that requirements are met.
"""
import ast
import hashlib
import json
from pathlib import PurePosixPath

GUIDANCE={
    'common':[
        'Implement the described behavior, not a placeholder or hard-coded demonstration.',
        'Keep public interfaces consistent across files; list all required dependencies and launch commands.',
        'Write deterministic unittest tests with meaningful expected results, normal cases, empty/boundary inputs and failures.',
        'Never weaken assertions merely to make a failing test pass. Distinguish observed results from proposed tests.',
        'Prefer small standard-library components. Do not invent library APIs; document uncertain assumptions.',
        'Check Unicode, resource cleanup, explicit encodings, and actionable error messages where relevant.',
    ],
    'cli':[
        'Keep reusable logic separate from argparse and main. Use a main guard so importing does not run the CLI.',
        'Test useful output, malformed inputs, nonzero error exits and a temporary-file round trip where relevant.',
    ],
    'utility':[
        'Specify input/output types and behavior for empty inputs and invalid values.',
        'Test public functions, invariants, round trips and repeated calls without shared-state leakage.',
    ],
    'web':[
        'Use relative browser API URLs, explicit content types and bounded request handling.',
        'Treat user strings as text rather than HTML. Check missing resources and invalid input responses.',
        'Separate request handling from business logic; test both. Document launch host/port and shutdown.',
    ],
}


def guidance(kind):
    return '\n'.join('- '+text for text in GUIDANCE['common']+GUIDANCE.get(kind,[]))


def source_digest(files):
    return hashlib.sha256(json.dumps(files,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()


def is_test_path(path):
    name=PurePosixPath(path).name.lower()
    return any(part.lower() in ('test','tests','__tests__') for part in PurePosixPath(path).parts[:-1]) or name.startswith('test') or name.endswith(('_test.py','.test.js','.spec.js','.test.ts','.spec.ts'))


def inspect(files,project):
    findings=[]
    tests=[]
    assertions=0
    imports=set()
    def note(path,category,message,line=None):
        if len(findings)<80:findings.append(dict(path=path,category=category,message=message,line=line))
    for path,text in files.items():
        name=PurePosixPath(path).name
        is_test=name.startswith('test') and name.endswith('.py')
        if is_test:tests.append(path)
        if not text.strip():note(path,'empty_file','File is empty; check whether implementation or documentation is missing.')
        if name.endswith('.py'):
            try:tree=ast.parse(text,filename=path)
            except (SyntaxError,RecursionError) as error:
                note(path,'syntax','Python could not be parsed: '+str(error)[:240]);continue
            meaningful=0
            for node in ast.walk(tree):
                if isinstance(node,ast.Import):imports.update(alias.name.split('.')[0] for alias in node.names)
                elif isinstance(node,ast.ImportFrom) and node.module:imports.add(node.module.split('.')[0])
                if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
                    body=node.body
                    if body and isinstance(body[0],ast.Expr) and isinstance(body[0].value,ast.Constant) and isinstance(body[0].value.value,str):body=body[1:]
                    if not body or all(isinstance(item,ast.Pass) or isinstance(item,ast.Expr) and isinstance(item.value,ast.Constant) and item.value.value is Ellipsis for item in body):
                        note(path,'possible_stub','Function '+node.name+' appears unimplemented; intentional abstract hooks may be valid.',node.lineno)
                if isinstance(node,ast.Raise) and node.exc is not None:
                    target=node.exc.func if isinstance(node.exc,ast.Call) else node.exc
                    if isinstance(target,ast.Name) and target.id=='NotImplementedError':note(path,'possible_stub','Raises NotImplementedError; verify this is intentional.',node.lineno)
                if isinstance(node,ast.ExceptHandler) and all(isinstance(item,ast.Pass) for item in node.body):
                    note(path,'silent_exception','Exception is silently ignored; confirm callers can detect failure.',node.lineno)
                if is_test and isinstance(node,ast.Assert):
                    meaningful+=1
                    if isinstance(node.test,ast.Constant):note(path,'weak_assertion','Constant assertion does not check application behavior.',node.lineno)
                if is_test and isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr.startswith('assert'):
                    meaningful+=1
                    if node.args and all(isinstance(argument,ast.Constant) for argument in node.args):
                        note(path,'weak_assertion','Assertion compares only literals; it may not exercise application behavior.',node.lineno)
            assertions+=meaningful
            if is_test and meaningful==0:note(path,'test_assertions','No obvious assertions found; helper/custom assertion frameworks may be missed.')
        if 'Replace this starter behavior' in text or 'Application starter</' in text:
            note(path,'starter_marker','Starter content remains; passing starter tests does not implement the requested application.')
    if not tests:note(None,'missing_tests','No test*.py files found. Other test frameworks are not assessed by this check.')
    if not any(PurePosixPath(path).name.lower().startswith('readme') for path in files):
        note(None,'missing_instructions','No README found with installation, launch and test instructions.')
    fingerprint=source_digest(files)
    evidence=project.get('test_result')
    matches=bool(evidence and evidence.get('revision')==project.get('revision') and evidence.get('source_digest')==fingerprint)
    status=evidence.get('evidence',{}).get('status') if evidence else None
    test_state='not_run' if not evidence else 'stale_or_unbound' if not matches else 'passed' if type(status) is int and status==0 else 'failed_or_unknown'
    review=project.get('review_result')
    review_matches=bool(review and review.get('revision')==project.get('revision') and review.get('source_digest')==fingerprint)
    return dict(source_digest=fingerprint,revision=project.get('revision'),findings=findings,findings_limited=len(findings)>=80,
                python_test_files=tests,obvious_assertions=assertions,imports=sorted(imports),
                test_state=test_state,review=review,review_state='not_run' if not review else 'current' if review_matches else 'stale_or_unbound',
                guidance=GUIDANCE['common']+GUIDANCE.get(project.get('kind'),[]),
                limitations=['Advisory static heuristics only; no generated code was executed.',
                             'Assertions found are not coverage or independent verification.',
                             'Passing tests and model approval do not prove application quality or readiness.'])
