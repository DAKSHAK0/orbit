"""Exercise both worker CLIs against a disposable Orbit and a slow fake model."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
from unittest.mock import patch
from urllib.error import HTTPError

import local_trial
from local_trial import CAST, join, sandbox
from test_deadline import ROOT, SECRET, TricklingModel
from test_delivery import WORKER


# Inject failures only after the disposable server has checked authorization.
FAULTS="""
from pathlib import Path
from time import sleep
class Faults(server.Handler):
    def send(self,obj,status=200,kind='application/json'):
        if self.path=='/worker-current' and status==200:
            Path('checked').touch()
            if Path('malformed').exists():
                return super().send(b'{"current":1}')
            if Path('unavailable').exists():
                return super().send({},503)
            if Path('slow').exists():
                self.send_response(200)
                self.end_headers()
                for _ in range(100):
                    self.wfile.write(b' ')
                    sleep(0.04)
                return
        return super().send(obj,status,kind)
"""
START=local_trial.START.replace('with server.ThreadingHTTPServer',FAULTS+'\nwith server.ThreadingHTTPServer').replace(
    "('127.0.0.1',0),server.Handler","('127.0.0.1',8787),Faults")


class Model(TricklingModel):
    def do_POST(self):
        if self.server.wait_for_check:
            end=monotonic()+3
            while not self.server.checked.exists() and monotonic()<end:
                sleep(0.01)
        super().do_POST()


def run(root,model,api,pool):
    first,a=join(api,*CAST[0])
    second,b=join(api,*CAST[1])
    owner,other=[api('login',dict(login=x['login']))['token'] for x in (first,second)]
    for actor,peer in ((b,a),(a,b)):
        api('act',dict(to=peer['id'],action='like'),actor['token'])
    folder=root/'.orbit-local'
    folder.mkdir()
    (folder/'aster.json').write_text(json.dumps(a))
    def grant():
        view=api('inbox',{},owner)[b['id']]
        return api('worker-pass',dict(to=b['id'],revision=view['revision'],
                   pass_version=view['pass_version'],limit=1),owner)['token']
    def activity():
        return api('owner-activity',{},owner)
    def invoke(mode,ticket,send):
        args=['--ticket'] if ticket else ['aster',b['id']]
        return subprocess.run([sys.executable,'-c',WORKER,str(ROOT/'worker.py'),*args,
            mode,'--model-port',str(model.server_port),'--model-timeout','10','--limit','1',
            *(['--send'] if send else [])],input=(ticket or '')+'\n',capture_output=True,
            text=True,timeout=7,cwd=root,env=dict(os.environ,HOME=str(root),USERPROFILE=str(root)))
    def cancel(mode,ticket,send,control):
        model.started.clear()
        model.closed.clear()
        calls=len(model.calls)
        future=pool.submit(invoke,mode,ticket,send)
        assert model.started.wait(3)
        control()
        result=future.result(timeout=2)
        assert result.returncode==1 and 'could not be verified' in result.stderr, result
        assert not result.stdout and SECRET not in result.stderr
        assert (ticket or a['token']) not in result.stderr
        assert model.closed.wait(1) and not model.overruns and len(model.calls)==calls+1
        assert not api('inbox',{},owner)[b['id']]['messages']
        assert not api('inbox',{},other)[a['id']]['messages']
        assert all(e['event']!='worker_replied' for e in activity()['events'])
        assert SECRET.encode() not in (root/'orbit.json').read_bytes()

    token=grant()
    view=api('inbox',{},owner)[b['id']]
    expected=dict(to=b['id'],revision=view['revision'],seq=0)
    def probe(key,**changes):
        return api('worker-current',dict(expected,**changes),key)
    def denied(key,**changes):
        try:
            probe(key,**changes)
        except HTTPError as exc:
            with exc:
                assert exc.code in (400,403)
        else:
            raise AssertionError('Unexpected status access')
    denied(token)  # Probing cannot bypass first-open accounting.
    denied(owner)
    denied('')
    denied(a['token'],seq=False)
    api('worker-context',{},token)
    denied(token,to=a['id'])
    before=activity()
    storage=(root/'orbit.json').stat().st_mtime_ns
    for key in [token,a['token']]:
        assert probe(key)==dict(current=True)
        assert probe(key,revision='stale')==dict(current=False)
        assert probe(key,seq=12)==dict(current=False)
    assert activity()==before and (root/'orbit.json').stat().st_mtime_ns==storage

    cancel('headers',token,True,lambda:api('worker-revoke',dict(to=b['id']),owner))
    denied(token)
    cancel('chunked',grant(),False,lambda:api('pause',{},other))
    assert probe(a['token'])==dict(current=False)
    api('resume',{},other)
    def toggle():
        api('pause',{},owner)
        api('resume',{},owner)
    cancel('eof',None,True,toggle)
    assert probe(a['token'])==dict(current=False)
    cancel('fixed',None,False,lambda:api('pause',{},other))
    api('resume',{},other)

    token=grant()
    api('worker-context',{},token)
    before=activity()
    for fault in ('malformed','unavailable','slow'):
        flag=root/fault
        flag.touch()
        cancel('eof',token,fault!='malformed',lambda:None)
        flag.unlink()
        assert activity()==before and before['replies_left']==1

    # Force a successful status round trip before the model completes.
    model.wait_for_check=True
    for sending in (False,True):
        model.checked.unlink(missing_ok=True)
        result=invoke('fast',token,sending)
        assert model.checked.exists() and result.returncode==0, result
        if not sending:
            assert result.stdout.splitlines()==['"Fast reply"','preview']
            assert activity()==before
        else:
            assert result.stdout.strip()=='sent'
    assert activity()['replies_left']==0
    assert [e['event'] for e in activity()['events']]==['worker_replied']+[e['event'] for e in before['events']]
    assert [m['text'] for m in api('inbox',{},other)[a['id']]['messages']]==['Fast reply']
    assert all(path=='/v1/chat/completions' and auth is None and 'worker.' not in str(body)
               and a['token'] not in str(body) for path,auth,body in model.calls)


if __name__=='__main__':
    with TemporaryDirectory() as temp, ThreadingHTTPServer(('127.0.0.1',0),Model) as model:
        root=Path(temp)
        copy_server(root)
        model.calls=[]
        model.overruns=[]
        model.started,model.closed=Event(),Event()
        model.checked=root/'checked'
        model.wait_for_check=False
        model.daemon_threads=False
        thread=Thread(target=model.serve_forever,kwargs={'poll_interval':0.05})
        thread.start()
        try:
            with patch.object(local_trial,'START',START), sandbox(root) as api, ThreadPoolExecutor(1) as pool:
                run(root,model,api,pool)
        finally:
            model.shutdown()
            thread.join()
    print('Passed worker cancellation, pause and resume, revoked passes, failed status checks and normal delivery.')
