"""Exercise real worker polling with fictional profiles, a temporary DB and a local fixture."""
from concurrent.futures import ThreadPoolExecutor
from http.server import HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch
from urllib.error import HTTPError

import local_trial
from local_trial import join, sandbox
from sandbox_files import copy_server
from test_delivery import WORKER
from test_model_id import ALIAS, EXPECTED, Model, ROOT, response
from test_pass_mode import OBSERVE
from worker import step

# Replace only the five-second polling sleep. The parent releases the child
# after inspecting first access and making a real owner or peer request.
POLL=WORKER.replace('runpy.run_path',"""
import time
def wait_for_peer(delay):
    assert 0<delay<=5 and not Path('sleeping').exists()
    Path('sleeping').touch()
    assert sys.stdin.readline().strip()=='continue'
time.sleep=wait_for_peer
runpy.run_path""")
SEND=dict(mode='send',if_turn=True)
QUESTION='What colour is the imaginary sea?'
REPLY='Violet at sunset.'


def exercise(root,model,api):
    first,a=join(api,'Sol','I paint imaginary oceans.')
    second,b=join(api,'Mica','I draw fictional islands.')
    owner,other=[api('login',dict(login=x['login']))['token'] for x in (first,second)]
    for actor,peer in ((a,b),(b,a)):
        api('act',dict(action='like',to=peer['id']),actor['token'])
    paired=dict(to=b['id'],if_turn=True)
    contexts=root/'contexts'
    contexts.touch()
    db=root/'orbit.json'
    def issue(limit=1):
        view=api('inbox',{},owner)[b['id']]
        return api('worker-pass',dict(to=b['id'],revision=view['revision'],
                   pass_version=view['pass_version'],limit=limit),owner)['token']
    def events():
        return [row['event'] for row in api('owner-activity',{},owner)['events']]
    def status():
        return api('worker-passes',{},owner)[b['id']]
    def messages():
        return api('inbox',{},owner)[b['id']]['messages']
    def denied(token,body,code=400,reason=None):
        try:
            api('worker-context',body,token)
        except HTTPError as error:
            with error:
                data=json.load(error)
                assert error.code==code and data.get('code')==reason
                assert set(data)<=set(('error','code'))
        else:
            raise AssertionError('Unexpected access to chat or turn status')

    preview=issue(0)
    denied(preview,SEND,403,'preview_only_pass')
    assert not status()['opened']
    token=issue(3)
    before=db.read_bytes()
    for bad in [False,1,'true',[],None,{}]:
        denied(token,dict(SEND,if_turn=bad))
        denied(a['token'],dict(paired,if_turn=bad))
    denied(token,dict(if_turn=True))
    denied(token,dict(mode='preview',if_turn=True))
    denied(token,dict(SEND,to=b['id']))
    denied(owner,paired)
    def poll(n):
        body,key=(SEND,token) if n%2 else (paired,a['token'])
        result=api('worker-context',body,key)
        assert set(result)=={'waiting'} and result['waiting'] is True
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(poll,range(12)))
    assert step(a,b['id'],ALIAS,True,api,lambda *_:1/0)=='waiting'
    assert step(dict(token=token),None,ALIAS,True,api,lambda *_:1/0)=='waiting'
    assert not contexts.read_text() and db.read_bytes()==before
    assert status()['remaining']==3 and not status()['opened'] and 'pass_opened' not in events()
    # Existing unconditional reads keep returning a full context.
    assert api('worker-context',dict(mode='send'),token)['profile']['name']=='Sol'
    assert status()['opened']
    contexts.write_text('')

    env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_') and k!='OPENAI_API_KEY'}
    env.update(HOME=str(root),USERPROFILE=str(root))
    marker=root/'sleeping'
    def run(action):
        token=issue()
        marker.unlink(missing_ok=True)
        model.calls=[]
        model.queue=[response(EXPECTED,REPLY)] if action=='reply' else []
        snapshot=db.read_bytes()
        opened=events().count('pass_opened')
        cmd=[sys.executable,'-c',POLL,str(ROOT/'worker.py'),'--ticket',ALIAS,'--send',
             '--model-port',str(model.server_port)]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                              cwd=root,env=env,text=True) as child:
            try:
                child.stdin.write(token+'\n')
                child.stdin.flush()
                end=monotonic()+5
                while not marker.exists() and child.poll() is None and monotonic()<end:
                    sleep(.01)
                assert marker.exists() and not status()['opened']
                assert not model.calls and not contexts.read_text() and db.read_bytes()==snapshot
                if action=='reply':
                    api('act',dict(action='message',to=a['id'],text=QUESTION),b['token'])
                elif action=='revoke':
                    api('worker-revoke',dict(to=b['id']),owner)
                else:
                    key=owner if action=='pause' else other
                    api('pause',{},key)
                    assert api('worker-context',paired,a['token'])==dict(stopped=True)
                    api('resume',{},key)
                out,err=child.communicate('continue\n',timeout=6)
            finally:
                if child.poll() is None:
                    child.kill()
        assert token not in out+err and QUESTION not in out+err and REPLY not in out+err
        if action!='reply':
            assert child.returncode==1 and out=='waiting\n' and 'inactive' in err
            assert not contexts.read_text() and not model.calls and not messages()
            assert events().count('pass_opened')==opened
        else:
            assert child.returncode==0 and out=='waiting\nsent\n' and not err
            assert len(model.calls)==1 and QUESTION in str(model.calls) and token not in str(model.calls)
            assert contexts.read_text().splitlines()==['read']
            assert events().count('pass_opened')==opened+1
            assert [m['text'] for m in messages()]==[QUESTION,REPLY]
            assert messages()[-1]['reply_to']==messages()[0]['seq']
        assert not api('worker-passes',{},owner)
    for action in ('revoke','pause','peer-pause','reply'):
        run(action)

    # Already sent the last message. The next pass must wait too.
    contexts.write_text('')
    token=issue(3)
    poll(0)
    poll(1)
    assert not status()['opened'] and not contexts.read_text()
    api('act',dict(action='message',to=a['id'],text='And at dawn?'),b['token'])
    assert step(dict(token=token),None,ALIAS,True,api,lambda *_:'Pale gold.')=='sent'
    assert status()['opened'] and status()['remaining']==2
    before=db.read_bytes()
    poll(1)
    assert db.read_bytes()==before and contexts.read_text().splitlines()==['read']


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
    print('Passed private waiting polls, first access, peer wake-up, pause, revocation and reply accounting.')
