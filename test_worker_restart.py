"""Restart Orbit under a live paired worker using one disposable fictional database."""
from contextlib import ExitStack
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
from test_model_id import ALIAS, EXPECTED, Model, ROOT, response
from test_pass_mode import OBSERVE
from test_waiting import POLL
from worker import paired_revision, step

FIRST='A fictional moonlit trail.'
QUESTION='Which imaginary constellation is above it?'
SECOND='The silver fox.'


def exercise(root,model,initial_wait):
    copy_server(root)
    contexts=root/'contexts'
    contexts.touch()
    marker=root/'sleeping'
    env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_') and k!='OPENAI_API_KEY'}
    env.update(HOME=str(root),USERPROFILE=str(root))
    model.calls=[]
    model.queue=[response(EXPECTED,text) for text in ([SECOND] if initial_wait else [FIRST,SECOND])]
    with ExitStack() as stack:
        server=stack.enter_context(ExitStack())
        api=server.enter_context(sandbox(root))
        _,a=join(api,'Zephyr','Fictional stargazer')
        _,b=join(api,'Mist','Fictional sky maps')
        for actor,peer in (((a,b),(b,a)) if initial_wait else ((b,a),(a,b))):
            api('act',dict(action='like',to=peer['id']),actor['token'])
        folder=root/'.orbit-local'
        folder.mkdir()
        (folder/'zephyr.json').write_text(json.dumps(a))
        key=a['token']
        peer=b['id']
        def view():
            return api('inbox',{},key)[peer]
        revision=view()['revision']
        old=paired_revision(a,peer,api)
        cmd=[sys.executable,'-c',POLL,str(ROOT/'worker.py'),'zephyr',peer,ALIAS,'--send',
             '--model-port',str(model.server_port),'--limit','1' if initial_wait else '2']
        child=stack.enter_context(subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE,cwd=root,env=env,text=True))
        stack.callback(lambda:child.kill() if child.poll() is None else None)
        end=monotonic()+5
        while not marker.exists() and child.poll() is None and monotonic()<end:
            sleep(.01)
        assert marker.exists()
        sent=[] if initial_wait else [FIRST]
        assert [m['text'] for m in view()['messages']]==sent
        assert len(model.calls)==len(sent)
        server.close()
        api=stack.enter_context(sandbox(root))
        assert view()['revision']==revision
        api('act',dict(action='message',to=a['id'],text=QUESTION),b['token'])
        snapshot=(root/'orbit.json').read_bytes()
        out,err=child.communicate('continue\n',timeout=6)
        assert out.splitlines()==['waiting' if initial_wait else 'sent','stopped'],out
        assert child.returncode==0 and not err
        assert len(model.calls)==len(sent) and QUESTION not in str(model.calls)
        assert contexts.read_text().splitlines()==['read']*len(sent)
        assert (root/'orbit.json').read_bytes()==snapshot
        current=paired_revision(a,peer,api)
        assert current!=old and current==paired_revision(a,peer,api)
        seq=view()['messages'][-1]['seq']
        assert api('worker-context',dict(to=peer,if_turn=True,expected_revision=old),key)==dict(stopped=True)
        for value,valid in ((old,False),(current,True)):
            assert api('worker-current',dict(to=peer,revision=value,seq=seq),key)==dict(current=valid)
        # A restart after the last monitor tick still invalidates the final write.
        payload=dict(to=peer,action='message',text='Stale draft',expected_revision=old,
                     expected_state='matched',expected_seq=seq,reply_to=seq)
        try:
            api('act',payload,key)
        except HTTPError as exc:
            with exc:
                assert exc.code==400
        else:
            raise AssertionError('A stale draft survived the restart')
        assert (root/'orbit.json').read_bytes()==snapshot
        assert contexts.read_text().splitlines()==['read']*len(sent)
        fresh=subprocess.run(cmd[:-1]+['1'],input='',capture_output=True,text=True,cwd=root,env=env,timeout=6)
        assert fresh.returncode==0 and fresh.stdout=='sent\n' and not fresh.stderr
        assert [m['text'] for m in view()['messages']]==sent+[QUESTION,SECOND]
        assert view()['messages'][-1]['reply_to']==seq and not model.queue
        assert api('worker-context',dict(to=peer,if_turn=True,expected_revision=current),key)==dict(waiting=True)
        assert api('worker-context',dict(to=peer,if_turn=True,expected_revision=old),key)==dict(stopped=True)
        for value in (old,current):
            assert value not in str(model.calls) and value not in (root/'orbit.json').read_text()
            assert value not in out+err+fresh.stdout+fresh.stderr
        assert key not in str(model.calls)


def restart_during_draft(root,send):
    copy_server(root)
    with ExitStack() as stack:
        server=stack.enter_context(ExitStack())
        api=server.enter_context(sandbox(root))
        _,a=join(api,'Aster','Fictional observatory')
        _,b=join(api,'Moss','Fictional forest')
        for actor,peer in ((b,a),(a,b)):
            api('act',dict(action='like',to=peer['id']),actor['token'])
        revision=paired_revision(a,b['id'],api)
        assert revision!=paired_revision(b,a['id'],api)
        assert api('worker-context',dict(to=a['id'],expected_revision=revision),b['token'])==dict(stopped=True)
        snapshot=(root/'orbit.json').read_bytes()
        displayed=[]
        def restart(*args):
            nonlocal api
            server.close()
            api=stack.enter_context(sandbox(root))
            return 'Fictional draft from the previous process'
        try:
            status=step(a,b['id'],ALIAS,send,lambda *args:api(*args),restart,displayed.append,
                        expected_revision=revision)
        except HTTPError as exc:
            with exc:
                assert send and exc.code==400
        else:
            assert not send and status=='stopped'
        assert not displayed and snapshot==(root/'orbit.json').read_bytes()
        assert (root/'contexts').read_text().splitlines()==['read']
        assert paired_revision(a,b['id'],api)!=revision
        assert not api('inbox',{},a['token'])[b['id']]['messages']


if __name__=='__main__':
    start=local_trial.START.replace("('127.0.0.1',0)", "('127.0.0.1',8787)")
    start=start.replace('import server\n','import server\n'+OBSERVE)
    with HTTPServer(('127.0.0.1',0),Model) as model, patch.object(local_trial,'START',start):
        model.status=200
        thread=Thread(target=model.serve_forever,kwargs={'poll_interval':0.05})
        thread.start()
        try:
            for waiting in (False,True):
                with TemporaryDirectory() as folder:
                    exercise(Path(folder),model,waiting)
            for send in (False,True):
                with TemporaryDirectory() as folder:
                    restart_during_draft(Path(folder),send)
        finally:
            model.shutdown()
            thread.join()
    print('Passed paired worker restart checks before and after sending, stale drafts and fresh delivery.')
