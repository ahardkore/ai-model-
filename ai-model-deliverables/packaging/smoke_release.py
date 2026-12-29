"""Smoke-test an extracted/installed release using only its own imports and data."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4


RUNTIME_PROBE = '''
import importlib, json, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from assistant import Assistant
from memory import history_page
from reasoning import facts
import geo32
assert geo32.lookup('capital of Japan') == ['Tokyo']
assert facts('capital of Japan') == 'Tokyo' and facts('iso alpha-2 code for Japan') == 'JP'
for name in ('autonomy_settings','book_jobs','studio','daily_improvement','chat_model_worker','cluster_client','cluster_worker','cluster_history','autonomy_proposals','growth_benchmark','chat_routing','cognition_lab','live_records','xmlsafe',
             'planner99','rank_scale99','transfer100','library93','travel99','civic99','prizes99',
             'history99','football99','calendar99','numerals99'):
    module = importlib.import_module(name)
    assert Path(module.__file__).resolve().parent == Path.cwd().resolve(), (name, module.__file__)
_lab = importlib.import_module('cognition_lab')
assert _lab.analyze_tool('causal', {'nodes':['a','b'],'edges':[['a','b']],'interventions':{'a':2}})['values'] == {'a':2.0,'b':2.0}
assert _lab.analyze_tool('constitution', {})['valid'] is True
assert _lab.analyze_tool('live', {'operation':'settings_changes','lines':[]})['exists'] is True
for name in ('book_job_worker','training_data_worker','index_job_worker','analysis_job_worker','evaluation_job_worker','job_supervisor'):
    assert Path(name+'.py').is_file(), name
    if sys.platform.startswith('linux'):
        module = importlib.import_module(name)
        assert Path(module.__file__).resolve().parent == Path.cwd().resolve(), name
from growth_benchmark import run
benchmark = run()
assert benchmark['suite'] == 'grove-growth-v1' and benchmark['passed'] == benchmark['total'] >= 17, benchmark
assert json.loads(Path('countries.json').read_text(encoding='utf8'))['JP'][1] == 'Tokyo'
assert json.loads(Path('evaluation.jsonl').read_text(encoding='utf8').splitlines()[0])['prompt']
assert json.loads(Path('cluster.example.json').read_text(encoding='utf8'))['workers']
assert Path('example.txt').read_text(encoding='utf8').strip()
assert Path('conversations.jsonl').is_file()  # May be an owner override on an installed Pi.
with TemporaryDirectory() as folder:
    root = Path(folder)
    bot = Assistant({'models':{},'profiles':{},'packs_db':str(root/'packs.db'),'index':False},root/'assistant.db')
    for question, route, answer in (('hello','Guide',None),('capital of Japan','Geography','Tokyo'),
                                    ('/calc 2 + 2','Calc','4'),('convert 42 to roman numerals','Numerals','XLII')):
        actual_route, actual_answer = bot.ask(question,'smoke','Local tools','Default')
        assert actual_route == route and actual_answer and (answer is None or answer in actual_answer), (question,actual_route,actual_answer)
    assert len(history_page(bot.db,'smoke')['turns']) == 4
    remote=Assistant({'models':{'Remote':'cluster:worker-tag'},'profiles':{},'packs_db':str(root/'remote-packs.db'),'index':False},root/'remote.db')
    with patch('cluster_client.Cluster') as factory,patch.object(remote,'load_engine',side_effect=AssertionError('local file fallback')):
        factory.return_value.complete.return_value='remote answer'
        assert remote.ask('hello','smoke','Remote','Default') == ('Remote','remote answer')
        assert remote.ask('hello','smoke','Remote','Default') == ('Remote','remote answer')
        assert factory.return_value.complete.call_args.kwargs['recent'] == [('hello','remote answer')]
    from chat_routing import defaults, save
    auto=Assistant({'models':{'A':'ollama:a','B':'ollama:b'},'profiles':{},'packs_db':str(root/'auto-packs.db'),'index':False,'chat_routing_root':str(root/'auto-settings')},root/'auto.db')
    settings=defaults();settings.update(enabled=True,default='A',models=['A','B'])
    save(auto.routing_root(),settings,auto.cfg['models'])
    with patch('ollama88.complete',side_effect=['GROVE_HANDOFF: outside capability','continued']) as complete:
        assert auto.ask('hello','smoke','Auto','Default') == ('Auto · general · A → B','continued')
        assert complete.call_count == 2
    assert history_page(auto.db,'smoke')['turn_routes'][0]['switched'] is True
'''


JOB_PROBE = '''
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
from book_jobs import BookJobs
from books import init
from knowledge import search

def wait(manager, token):
    deadline = time.monotonic()+30
    while time.monotonic() < deadline:
        result = manager.get(token,'smoke')
        if result['state'] == 'done':
            return result
        time.sleep(.1)
    raise RuntimeError('Packaged job timed out: '+token)

with TemporaryDirectory() as folder:
    root = Path(folder)
    studio = root/'studio'; (studio/'documents').mkdir(parents=True)
    upload = TemporaryDirectory()
    Path(upload.name,'upload').write_text('Grove indexing smoke.',encoding='utf8')
    manager = BookJobs(root=root/'index-jobs')
    token = manager.start_index('smoke',upload,studio,studio/'index.db','smoke.txt',False)
    result = wait(manager,token)
    assert result == {'state':'done','message':'Document indexed · 1 passages'}, result
    assert search(studio/'index.db','Grove')[0][0] == 'smoke.txt'
    assert (studio/'documents/smoke.txt').read_text(encoding='utf8') == 'Grove indexing smoke.'

    database = root/'library.db'
    with closing(sqlite3.connect(database)) as db, db:
        init(db)
        db.execute('INSERT INTO book_text(session,book,seq,label,body) VALUES (?,?,?,?,?)',
                   ('smoke',1,1,'','Grove indexing smoke for portable workers'))
    manager = BookJobs(root=root/'analysis-jobs')
    token = manager.start_embeddings('smoke',TemporaryDirectory(),database)
    result = wait(manager,token)
    assert result.get('state') == 'done' and 'terms' in result.get('message',''), result
    with closing(sqlite3.connect(database)) as db:
        assert db.execute('SELECT count(*) FROM book_words WHERE session=?',('smoke',)).fetchone()[0] > 0

    suite = root/'empty.jsonl'; suite.touch()
    manager = BookJobs(root=root/'evaluation-jobs')
    token = manager.start_evaluation('smoke',TemporaryDirectory(),root/'unused.npz',suite)
    result = wait(manager,token)
    assert result == {'state':'done','error':'Evaluation suite is empty'}, result
'''


def request(path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {'X-Pi':'1','Content-Type':'application/json'} if data is not None else {}
    try:
        with urlopen(Request('http://127.0.0.1:8080'+path,data=data,headers=headers),timeout=5) as response:
            return response.status,response.read()
    except HTTPError as error:
        raise RuntimeError(f'{path}: HTTP {error.code}: {error.read().decode("utf8","replace")}') from error


def interpreter_path(python):
    # Keep venv symlinks: resolving bin/python to the system executable drops
    # the installed environment's site-packages, especially on Pi.
    return str(Path(python).absolute())


def check(app,python):
    app=Path(app).resolve()
    python=interpreter_path(python)
    env=dict(os.environ,PYTHONPATH='',PYTHONDONTWRITEBYTECODE='1',PYTHONOPTIMIZE='',OPENBLAS_NUM_THREADS='1',GROVE_IDLE_SECONDS='60')
    if not sys.platform.startswith('win'):
        # CodeWorkspace uses POSIX dir_fd primitives; on Windows the
        # dashboard correctly refuses it at startup, so leave it unset
        # there (the probe above exercises the lab in-tree instead).
        env['GROVE_PROJECT_ROOT']=str(app)
    # Assert actual cross-process exclusion, including on the Windows runner.
    with tempfile.TemporaryDirectory() as folder:
        lock=Path(folder)/'smoke.lock'
        child="import file_locks as f;import sys;p=open(sys.argv[1],'a');f.flock(p,f.LOCK_EX|f.LOCK_NB)"
        parent="import file_locks as f,subprocess,sys;p=open(sys.argv[1],'a');f.flock(p,f.LOCK_EX);r=subprocess.run([sys.executable,'-X','utf8','-c',sys.argv[2],sys.argv[1]],capture_output=True);assert r.returncode!=0;assert b'BlockingIOError' in r.stderr"
        subprocess.run([python,'-X','utf8','-B','-c',parent,str(lock),child],cwd=app,env=env,check=True)
    subprocess.run([python,'-X','utf8','-B','-c',RUNTIME_PROBE],cwd=app,env=env,check=True)
    if sys.platform.startswith('linux'):
        subprocess.run([python,'-X','utf8','-B','-c',JOB_PROBE],cwd=app,env=env,check=True)
    with tempfile.TemporaryFile() as log:
        process=subprocess.Popen([python,'-X','utf8','-B','dashboard.py'],cwd=app,env=env,stdout=log,stderr=log)
        try:
            for attempt in range(60):
                if process.poll() is not None:raise RuntimeError('Packaged dashboard exited before readiness')
                try:
                    status,body=request('/status')
                    data=json.loads(body)
                    assert status==200 and 'Local tools' in data['models'] and 'Default' in data['profiles'] and 'Evidence reader' in data['profiles'],data
                    break
                except (URLError,TimeoutError,ConnectionError):time.sleep(1)
            else:raise RuntimeError('Packaged dashboard readiness timeout')
            for route in ('/','/assets/shared.js','/assets/applications.js','/assets/activity.js','/assets/autonomy_settings.js','/assets/chat_routing.js','/assets/dashboard.css'):
                status,body=request(route)
                assert status==200 and body,route
                if route=='/':assert b'id="model"' in body and b'id="profile"' in body,route
            for route in ('/activity','/autonomy/settings','/chat-routing'):
                status,body=request(route)
                data=json.loads(body)
                assert status==200 and isinstance(data,dict) and 'error' not in data,(route,data)
                if route=='/activity':assert 'growth' in data,(route,data)
                if route=='/chat-routing':assert type(data['settings']['enabled']) is bool and type(data['available']) is bool,(route,data)
            session='installer-smoke-'+uuid4().hex
            def api(action,**fields):
                status,body=request('/api',dict(action=action,session=session,**fields))
                data=json.loads(body)
                assert status==200 and 'error' not in data,(action,status,data)
                return data
            try:
                data=api('ask',text='capital of Japan',model='Local tools',profile='Default')
                assert data['route']=='Geography' and len(data['turns'])==1 and data['turns'][0][0]=='capital of Japan' and 'Tokyo' in data['turns'][0][1],data
                data=api('ask',text='/calc 2 + 2',model='Local tools',profile='Default')
                assert data['route']=='Calc' and data['turns'][-1]==['/calc 2 + 2','4'],data
                for action in ('history','historyPage'):
                    data=api(action)
                    assert len(data['turns'])==2 and data['turns'][1]==['/calc 2 + 2','4'] and data['has_more'] is False,(action,data)
                # The cognition lab must work in the installed tree, not
                # just in the checkout: one tranche-12 and one tranche-13+
                # tool through the real dashboard handler. POSIX only:
                # handler requires the dir_fd coding workspace (above).
                if not sys.platform.startswith('win'):
                    data=api('cognitionAnalyze',tool='causal',text='{"nodes":["a","b"],"edges":[["a","b"]],"interventions":{"a":2}}')
                    assert data['values']=={'a':2.0,'b':2.0},data
                    data=api('cognitionAnalyze',tool='constitution',text='{"operation":"constitution"}')
                    assert data['valid'] is True and data['hierarchy'][0]=='truth_correspondence',data
                    data=api('cognitionAnalyze',tool='live',text='{"operation":"settings_changes","lines":[]}')
                    assert data['exists'] is True and data['entries']==0,data
            finally:
                data=api('clear')
                assert data['turns']==[],data
            if process.poll() is not None:raise RuntimeError('Packaged dashboard exited during smoke')
            print('Packaged dashboard, assets, settings, monitoring, chat/history, geography, data and process locks passed.'+
                  (' Linux durable jobs passed.' if sys.platform.startswith('linux') else ' Windows POSIX job execution was not attempted.'))
        except BaseException:
            log.seek(0)
            print(log.read().decode('utf8','replace'),file=sys.stderr)
            raise
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill();process.wait()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app',required=True)
    parser.add_argument('--python',default=sys.executable)
    args=parser.parse_args()
    check(args.app,args.python)
