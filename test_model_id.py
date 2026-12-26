"""Check the local model ID on every completion, using only temporary fictional data."""
from http.server import HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from arena import seed
import local_trial
from local_trial import CAST, join, sandbox
import readiness
from sandbox_files import copy_server
from test_delivery import WORKER
from test_model import Fixture
from worker import completion_text, ModelMismatch, MODEL_MISMATCH_EXIT

ROOT=Path(__file__).resolve().parent
ALIAS='fictional-router'
EXPECTED='fictional-local:v2'
SWITCH='unexpected-private-label'
DRAFT='Unreleased draft from a different server'
ABSENT=object()
DECISION='{"action":"like"}'


def response(identifier,text):
    value=dict(choices=[dict(finish_reason='stop',message=dict(role='assistant',content=text))])
    if identifier is not ABSENT:
        value['model']=identifier
    return json.dumps(value).encode()


class Model(Fixture):
    def do_POST(self):
        self.server.body=self.server.queue.pop(0) if self.server.queue else b'{}'
        super().do_POST()


def parser_cases():
    for value in (ABSENT,None,0,True,[],{},'',EXPECTED.upper(),EXPECTED+' ',ALIAS,SWITCH):
        raw=response(value,DRAFT)
        assert completion_text(raw)==DRAFT
        try:
            completion_text(raw,expected_model=EXPECTED)
        except ModelMismatch as error:
            assert SWITCH not in str(error) and DRAFT not in str(error)
        else:
            raise AssertionError('Accepted missing or incorrect model ID')
    assert completion_text(response(EXPECTED,'Hello'),expected_model=EXPECTED)=='Hello'
    ambiguous=b'{"model":"unexpected",'+response(EXPECTED,DRAFT)[1:]
    try:
        completion_text(ambiguous,expected_model=EXPECTED)
    except ValueError:
        pass
    else:
        raise AssertionError('Duplicate model field accepted')


def exercise(root,model):
    port=str(model.server_port)
    env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_') and k!='OPENAI_API_KEY'}
    env.update(HOME=str(root),USERPROFILE=str(root))
    def answers(rows):
        assert not model.queue
        model.queue=[response(identifier,text) for identifier,text in rows]
    def invoke(script,rows,*args,code=0,token=None):
        answers(rows)
        count=len(model.calls)
        cmd=[sys.executable]
        if token:
            cmd+=['-c',WORKER]
        cmd+=[str(ROOT/script),*args,'--model-port',port]
        result=subprocess.run(cmd,input=token+'\n' if token else '',capture_output=True,
                              text=True,cwd=root,env=env,timeout=12)
        output=result.stdout+result.stderr
        assert result.returncode==code and 'Traceback' not in output,output
        assert all(v not in output for v in [DRAFT,SWITCH,EXPECTED]+([token] if token else []))
        assert not model.queue and len(model.calls)==count+len(rows)
        if code==MODEL_MISMATCH_EXIT:
            assert 'model ID' in output
        return result
    flags=['--expect-model',EXPECTED]
    probe=['--model',ALIAS]
    invoke('check_local.py',[(ABSENT,'Hello'),(SWITCH,DECISION)],*probe)
    invoke('check_local.py',[(EXPECTED,'Hello'),(EXPECTED,DECISION)],*probe,*flags)
    invoke('check_local.py',[(EXPECTED,'Hello'),(ABSENT,DECISION)],*probe,*flags,code=9)
    invoke('check_local.py',[(EXPECTED,'Preview'),(EXPECTED,'Greeting'),(SWITCH,DRAFT)],
           *probe,*flags,'--conversation','--show-chat',code=9)
    for invalid in ('', ' ', ' leading', 'trailing ', 'line\nbreak', 'worker.'+'x'*43):
        invoke('check_local.py',[],*probe,'--expect-model',invalid,code=2)
    invoke('readiness.py',[],*flags,code=2)
    invoke('arena.py',[],'run',*probe,*flags,'--provider','openai',code=2)

    # Exercise the real endpoint subprocesses without recursively launching verify.py.
    def dispatch(script,*args):
        return readiness.execute(script,*args) if script=='check_local.py' else 0
    texts=['Hello',DECISION,'Moonlight','Rain','Hiking','Preview','Hello there','A comet?',
           'Discard this','A shooting star','Where?']
    for switch in (0,1,3,10,None):
        replies=[(EXPECTED,t) for t in texts]
        if switch is not None:
            replies=replies[:switch]+[(SWITCH,DRAFT)]
        answers(replies)
        count=len(model.calls)
        with patch('readiness.shutil.which',return_value='node'):
            report=readiness.assess(ALIAS,int(port),dispatch,challenge=True,expected_model=EXPECTED)
        assert not model.queue and len(model.calls)==count+len(replies)
        assert all(x not in str(report) for x in (DRAFT,SWITCH,EXPECTED,ALIAS))
        expected='passed' if switch is None else 'failed'
        assert report['local_checks']==report['checks']['reported_model_id']==expected
        if switch==3:
            assert report['challenge_failure_stage']=='Untrusted chat'
            assert 'model ID' in report['challenge_failure']
            assert report['checks']['configured_endpoint_conversation']=='skipped'
        assert 'model identity and reply quality' in report['unverified']

    copy_server(root)
    start=local_trial.START.replace("('127.0.0.1',0)", "('127.0.0.1',8787)")
    with patch.object(local_trial,'START',start), sandbox(root) as api:
        access,a=join(api,*CAST[0])
        _,b=join(api,*CAST[1])
        owner=api('login',dict(login=access['login']))['token']
        for actor,peer in ((b,a),(a,b)):
            api('act',dict(action='like',to=peer['id']),actor['token'])
        view=api('inbox',{},owner)[b['id']]
        token=api('worker-pass',dict(to=b['id'],revision=view['revision'],
                  pass_version=view['pass_version'],limit=1),owner)['token']
        cli=['--ticket',ALIAS,*flags]
        def inbox():
            return api('inbox',{},b['token'])[a['id']]['messages']
        for ident,opts in [(ABSENT,[]),(SWITCH,['--send'])]:
            result=invoke('worker.py',[(ident,DRAFT)],*cli,*opts,code=9,token=token)
            assert not result.stdout and not inbox() and not api('inbox',{},owner)[b['id']]['messages']
            assert api('owner-activity',{},owner)['replies_left']==1
        assert 'Preview' in invoke('worker.py',[(EXPECTED,'Preview')],*cli,token=token).stdout
        assert not inbox()
        invoke('worker.py',[(EXPECTED,'Good evening')],*cli,'--send',token=token)
        assert [m['text'] for m in inbox()]==['Good evening']
        assert api('owner-activity',{},owner)['replies_left']==0
        api('act',dict(to=a['id'],action='message',text='A night walk?'),b['token'])
        folder=root/'.orbit-local'
        folder.mkdir(exist_ok=True)
        (folder/'aster.json').write_text(json.dumps(a))
        invoke('worker.py',[(SWITCH,DRAFT)],'aster',b['id'],ALIAS,*flags,'--send','--limit','1',code=9)
        assert len(inbox())==2 and DRAFT.encode() not in (root/'orbit.json').read_bytes()
        state=root/'roster.json'
        people=seed(api,state,CAST[:4])
        invoke('arena.py',[(SWITCH,DECISION)],'run',*probe,*flags,'--state',str(state),
               '--rounds','3','--parallel','1','--approve-fictional',code=9)
        assert all(not api('inbox',{},p['token']) for p in people)
    for path,auth,body in model.calls:
        assert path=='/v1/chat/completions' and auth is None and body['model']==ALIAS
        assert all(x not in str(body) for x in (EXPECTED,token,a['token'],DRAFT))


if __name__=='__main__':
    parser_cases()
    with TemporaryDirectory() as folder, HTTPServer(('127.0.0.1',0),Model) as model:
        model.queue=[]
        model.status=200
        model.calls=[]
        thread=Thread(target=model.serve_forever,kwargs={'poll_interval':0.05})
        thread.start()
        try:
            exercise(Path(folder),model)
        finally:
            model.shutdown()
            thread.join()
    print('Passed local response ID checks, aliases, mid-chat switches, worker allowances, arena stops and private readiness reporting.')
