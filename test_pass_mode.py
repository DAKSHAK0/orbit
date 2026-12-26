"""Use a disposable server and fictional endpoint to verify pass intent and first access."""
from concurrent.futures import ThreadPoolExecutor
from http.server import HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError

import local_trial
from local_trial import join, sandbox
from sandbox_files import copy_server
from test_delivery import WORKER
from test_model_id import ALIAS, EXPECTED, Model, ROOT, response
from worker import step

BIO='I draw fictional waterfalls'
CHAT='Do imaginary birds swim?'
# Count context construction separately from requests and persisted access events.
OBSERVE="""
original=server.worker_context
def observed(*args):
    with open('contexts','a') as out:
        print('read',file=out)
    return original(*args)
server.worker_context=observed
"""


def exercise(root,model,api):
    env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_') and k!='OPENAI_API_KEY'}
    env.update(HOME=str(root),USERPROFILE=str(root))
    access,a=join(api,'Marigold',BIO)
    _,b=join(api,'Clove','Fictional birdwatcher')
    owner=api('login',dict(login=access['login']))['token']
    for actor,peer in ((b,a),(a,b)):
        api('act',dict(action='like',to=peer['id']),actor['token'])
    api('act',dict(action='message',to=a['id'],text=CHAT),b['token'])
    contexts=root/'contexts'
    contexts.touch()

    def issue(limit):
        view=api('inbox',{},owner)[b['id']]
        return api('worker-pass',dict(to=b['id'],revision=view['revision'],
                   pass_version=view['pass_version'],limit=limit),owner)['token']

    def passes():
        return api('worker-passes',{},owner)

    def events():
        return [row['event'] for row in api('owner-activity',{},owner)['events']]

    def messages():
        return [m['text'] for m in api('inbox',{},owner)[b['id']]['messages']]

    def invoke(token,*flags,code=0,answers=()):
        model.calls=[]
        model.queue=[response(EXPECTED,text) for text in answers]
        cmd=[sys.executable,'-c',WORKER,str(ROOT/'worker.py'),'--ticket',ALIAS,
             '--model-port',str(model.server_port),*flags]
        proc=subprocess.run(cmd,input=token+'\n',capture_output=True,text=True,
                            cwd=root,env=env,timeout=10)
        output=proc.stdout+proc.stderr
        assert proc.returncode==code and 'Traceback' not in output
        assert all(v not in output for v in (BIO,CHAT,token,owner))
        assert len(model.calls)==len(answers) and not model.queue
        assert all(auth is None and token not in str(body) for _,auth,body in model.calls)
        if code:
            assert not proc.stdout
        return output

    def denied(token,body,status,reason=None):
        try:
            api('worker-context',body,token)
        except HTTPError as exc:
            with exc:
                result=json.load(exc)
                assert exc.code==status and result.get('code')==reason
                assert set(result)<=set(('error','code'))
                assert all(v not in str(result) for v in (BIO,CHAT,token,owner))
        else:
            raise AssertionError('Invalid mode or pass returned context')

    token=issue(0)
    before=(root/'orbit.json').read_bytes()
    activity=events()
    assert 'Preview-only pass' in invoke(token,'--send',code=2)
    assert not passes()[b['id']]['opened'], 'Rejected send opened a preview-only pass'
    assert 'Preview-only pass' in invoke(token,'--send','--preflight',code=2,answers=['Test only'])
    assert all(v not in str(model.calls) for v in (BIO,CHAT))
    try:
        step(dict(token=token),None,ALIAS,True,api,lambda *_:1/0)
    except ValueError as exc:
        assert 'Preview-only pass' in str(exc)
    else:
        raise AssertionError('Worker accepted preview-only send')
    for value in (None,'SEND','',True,1,[],{}):
        denied(token,dict(mode=value),400)
    denied(token,dict(mode='send',to=b['id']),400)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _:denied(token,dict(mode='send'),403,'preview_only_pass'),range(6)))
    assert not passes()[b['id']]['opened'] and events()==activity
    assert (root/'orbit.json').read_bytes()==before and not contexts.read_text()
    assert 'A draft' in invoke(token,answers=['A draft'])
    assert contexts.read_text().splitlines()==['read','read']
    assert passes()[b['id']]['opened'] and events().count('pass_opened')==1
    assert api('worker-context',dict(mode='preview'),token)==api('worker-context',{},token)
    denied(token,dict(mode='send'),403,'preview_only_pass')
    assert messages()==[CHAT] and events().count('pass_opened')==1
    api('worker-revoke',dict(to=b['id']),owner)
    denied(token,dict(mode='send'),403,'inactive_pass')
    assert 'inactive' in invoke(token,'--send',code=1)
    token=issue(1)
    api('pause',{},owner)
    api('resume',{},owner)
    denied(token,dict(mode='send'),403,'inactive_pass')
    token=issue(1)
    contexts.write_text('')
    assert 'sent' in invoke(token,'--send',answers=['Yes, in imaginary lakes.'])
    assert contexts.read_text().splitlines()==['read']
    assert messages()==[CHAT,'Yes, in imaginary lakes.'] and not passes()
    assert events().count('pass_opened')==2 and events().count('worker_replied')==1
    denied(token,dict(mode='send'),403,'inactive_pass')


if __name__=='__main__':
    with TemporaryDirectory() as folder, HTTPServer(('127.0.0.1',0),Model) as model:
        root=Path(folder)
        copy_server(root)
        start=local_trial.START.replace("('127.0.0.1',0)", "('127.0.0.1',8787)")
        start=start.replace('import server\n','import server\n'+OBSERVE)
        model.status=200
        thread=Thread(target=model.serve_forever,kwargs={'poll_interval':0.05})
        thread.start()
        try:
            with patch.object(local_trial,'START',start),sandbox(root) as api:
                exercise(root,model,api)
        finally:
            model.shutdown()
            thread.join()
    print('Passed preview-only send rejection, context isolation, first access, revocation, pause and delivery.')
