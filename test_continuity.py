"""Paired worker continuity across polling sleeps, using only disposable fictional chats."""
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
from worker import step, paired_revision
from urllib.error import HTTPError

import local_trial
from local_trial import join, sandbox
from sandbox_files import copy_server
from test_model_id import ALIAS, EXPECTED, Model, ROOT, response
from test_pass_mode import OBSERVE
from test_waiting import POLL

FIRST='Lanterns in an imaginary forest.'
QUESTION='What is beyond the fictional bridge?'
SECOND='A violet meadow.'


def client_checks():
    user=dict(token='fictional')
    revision='a'*24
    for invalid in ({},[],dict(revision=True),dict(revision=revision),dict(revision='initial'),dict(revision=revision,messages=[]),
                    dict(revision=' initial'),dict(stopped=1),dict(waiting=True)):
        try:
            paired_revision(user,'peer',lambda *_:invalid)
        except ValueError:
            pass
        else:
            raise AssertionError('Malformed startup response accepted')
    bound='run.'+'a'*64
    assert paired_revision(user,'peer',lambda *_:dict(revision=bound))==bound
    assert paired_revision(user,'peer',lambda *_:dict(stopped=True)) is None
    # Independently reject an inconsistent response before calling the model.
    assert step(user,'peer',ALIAS,True,lambda *_:dict(revision='b'*24),
                lambda *_:1/0,expected_revision=revision)=='stopped'


def protocol_checks(root,api,a,b,owner,revision):
    def denied(body,key):
        try:
            api('worker-context',body,key)
        except HTTPError as error:
            with error:
                assert error.code==400
        else:
            raise AssertionError('Invalid revision request accepted')
    peer=b['id']
    grant=api('worker-pass',dict(to=peer,limit=1,revision=revision,
              pass_version=api('inbox',{},owner)[peer]['pass_version']),owner)['token']
    before=(root/'orbit.json').read_bytes()
    start=dict(to=peer,revision_only=True)
    poll=dict(to=peer,if_turn=True,expected_revision=revision)
    for key in (owner,grant):
        denied(start,key)
        denied(poll,key)
    for bad in (None,True,1,'','initial ',revision.upper()+'!',[],{}):
        denied(dict(poll,expected_revision=bad),a['token'])
    for body in (dict(start,if_turn=True),dict(to=peer,revision_only=1),
                 dict(to=peer,expected_revision=revision),dict(poll,if_turn=False)):
        denied(body,a['token'])
    bound_start=dict(start,bind_instance=True)
    for key in (owner,grant):
        denied(bound_start,key)
    for bad in (False,None,1,[],'true'):
        denied(dict(start,bind_instance=bad),a['token'])
    assert api('worker-context',start,a['token'])==dict(revision=revision)
    bound=paired_revision(a,peer,api)
    assert api('worker-context',dict(poll,expected_revision=bound),a['token'])==dict(waiting=True)
    assert api('worker-context',poll,a['token'])==dict(waiting=True)
    assert api('worker-context',dict(poll,expected_revision='initial'),a['token'])==dict(stopped=True)
    assert not api('worker-passes',{},owner)[peer]['opened']
    assert before==(root/'orbit.json').read_bytes() and not (root/'contexts').read_text()
    api('worker-revoke',dict(to=peer),owner)


def run(root,model,api,action,initial_wait=False):
    access,a=join(api,'Kite','I collect imaginary lanterns.')
    other,b=join(api,'Leaf','I paint fictional bridges.')
    left,right=[api('login',dict(login=x['login']))['token'] for x in (access,other)]
    turns=((a,b),(b,a)) if initial_wait else ((b,a),(a,b))
    for actor,peer in turns:
        api('act',dict(action='like',to=peer['id']),actor['token'])
    folder=root/'.orbit-local'
    folder.mkdir()
    (folder/'kite.json').write_text(json.dumps(a))
    contexts=root/'contexts'
    contexts.touch()
    marker=root/'sleeping'
    env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_') and k!='OPENAI_API_KEY'}
    env.update(HOME=str(root),USERPROFILE=str(root))
    model.calls=[]
    model.queue=[response(EXPECTED,text) for text in ([SECOND] if initial_wait else [FIRST,SECOND])]
    def view():
        return api('inbox',{},left)[b['id']]
    revision=view()['revision']
    if initial_wait and action=='continue':
        protocol_checks(root,api,a,b,left,revision)
    cmd=[sys.executable,'-c',POLL,str(ROOT/'worker.py'),'kite',b['id'],ALIAS,'--send',
         '--model-port',str(model.server_port),'--limit','1' if initial_wait else '2']
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          cwd=root,env=env,text=True) as child:
        try:
            end=monotonic()+5
            while not marker.exists() and child.poll() is None and monotonic()<end:
                sleep(.01)
            assert marker.exists()
            before=[] if initial_wait else [FIRST]
            assert [m['text'] for m in view()['messages']]==before
            assert len(model.calls)==len(before)
            if action in ('pause','peer-pause','pause-no-reply'):
                key=right if action=='peer-pause' else left
                api('pause',{},key)
                api('resume',{},key)
            elif action=='profile':
                api('profile',dict(name='Leaf',bio='I now draw imaginary rivers.'),right)
            if action!='pause-no-reply':
                api('act',dict(action='message',to=a['id'],text=QUESTION),b['token'])
                before.append(QUESTION)
            assert (view()['revision']==revision)==(action=='continue')
            snapshot=(root/'orbit.json').read_bytes()
            out,err=child.communicate('continue\n',timeout=6)
        finally:
            if child.poll() is None:
                child.kill()
    first_status='waiting' if initial_wait else 'sent'
    if action=='continue':
        assert out.splitlines()==[first_status,'sent'] and not model.queue
        assert QUESTION in str(model.calls[-1])
        before.append(SECOND)
        msgs=view()['messages']
        assert msgs[-1]['reply_to']==msgs[-2]['seq']
    else:
        assert out.splitlines()==[first_status,'stopped'], (action,out)
        assert QUESTION not in str(model.calls)
        assert (root/'orbit.json').read_bytes()==snapshot
    assert child.returncode==0 and not err
    assert revision not in str(model.calls) and a['token'] not in str(model.calls)
    assert [m['text'] for m in view()['messages']]==before
    assert len(model.calls)==int(not initial_wait)+int(action=='continue')
    assert contexts.read_text().splitlines()==['read']*len(model.calls)


if __name__=='__main__':
    client_checks()
    with HTTPServer(('127.0.0.1',0),Model) as model:
        model.status=200
        thread=Thread(target=model.serve_forever,kwargs={'poll_interval':0.05})
        thread.start()
        try:
            start=local_trial.START.replace("('127.0.0.1',0)", "('127.0.0.1',8787)")
            start=start.replace('import server\n','import server\n'+OBSERVE)
            for initial in (False,True):
                for action in ('pause','peer-pause','pause-no-reply','profile','continue'):
                    with TemporaryDirectory() as folder:
                        root=Path(folder)
                        copy_server(root)
                        with patch.object(local_trial,'START',start),sandbox(root) as api:
                            run(root,model,api,action,initial)
        finally:
            model.shutdown()
            thread.join()
    print('Passed paired worker polling continuity, brief pauses by either owner, profile edits and ordinary replies.')
