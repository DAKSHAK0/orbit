"""Simulate trickling HTTP responses against disposable fictional chats."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic, sleep
from unittest.mock import patch

from arena import decide
import local_trial
from local_trial import CAST, join, sandbox
from model_http import ModelTimeout
import readiness
from worker import generate, step
from test_delivery import WORKER

ROOT=Path(__file__).resolve().parent
SECRET='Unreleased fictional draft'
BUDGET=0.25


class TricklingModel(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        mode=request['model']
        self.server.calls.append((self.path,self.headers.get('Authorization'),request))
        text='Fast reply' if mode=='fast' else SECRET
        raw=json.dumps(dict(choices=[dict(finish_reason='stop',
            message=dict(role='assistant',content=text))])).encode()
        if mode=='fast':
            self.send_response(200)
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        try:
            if mode=='headers':
                self.wfile.write(b'HTTP/1.1 200 OK\r\nX-Slow: ')
                piece=b'x'
            else:
                self.send_response(200)
                if mode=='chunked':
                    self.send_header('Transfer-Encoding','chunked')
                elif mode=='fixed':
                    self.send_header('Content-Length',str(len(raw)+10000))
                self.end_headers()
                # Syntactically complete JSON must still be discarded when the
                # enclosing HTTP response never finishes.
                if mode=='chunked':
                    self.wfile.write(b'%x\r\n'%len(raw)+raw+b'\r\n')
                    piece=b'1\r\n \r\n'
                else:
                    self.wfile.write(raw)
                    piece=b' '
            self.server.started.set()
            end=monotonic()+2.5
            while monotonic()<end:
                self.wfile.write(piece)
                sleep(0.02)
            self.server.overruns.append(mode)
        except OSError:
            pass
        finally:
            self.server.closed.set()


def check_timeout(server,call):
    server.started.clear()
    server.closed.clear()
    count=len(server.calls)
    start=monotonic()
    try:
        call()
    except ModelTimeout:
        pass
    else:
        raise AssertionError('Expected total deadline')
    assert BUDGET*0.75<=monotonic()-start<1.6
    assert server.started.is_set() and server.closed.wait(1)
    assert len(server.calls)==count+1
    assert not any(t.name=='Orbit model deadline' for t in threading.enumerate())


def run(root,server):
    port=server.server_port
    copy_server(root)
    # The CLI always connects to Orbit on 8787. Bind a disposable server
    # before starting a worker, just as in the delivery tests.
    start=local_trial.START.replace("('127.0.0.1',0)", "('127.0.0.1',8787)")
    with patch.object(local_trial,'START',start), sandbox(root) as api:
        access,a=join(api,*CAST[0])
        _,b=join(api,*CAST[1])
        owner=api('login',dict(login=access['login']))['token']
        for actor,peer in ((b,a),(a,b)):
            api('act',dict(to=peer['id'],action='like'),actor['token'])
        view=api('inbox',{},owner)[b['id']]
        grant=api('worker-pass',dict(to=b['id'],revision=view['revision'],
            pass_version=view['pass_version'],limit=1),owner)
        previews=[]
        def attempt(mode,send):
            return step(grant,None,mode,send,api,partial(generate,port=port,timeout=BUDGET),previews.append)
        for mode,send in [('headers',False),('fixed',True),('chunked',True),('eof',False)]:
            check_timeout(server,lambda:attempt(mode,send))
            assert not previews
            assert api('inbox',{},a['token'])[b['id']]['messages']==[]
            assert api('inbox',{},b['token'])[a['id']]['messages']==[]
            status=api('owner-activity',{},owner)
            assert status['replies_left']==1 and status['active_passes']==1
            assert not any(e['event']=='worker_replied' for e in status['events'])
            assert SECRET.encode() not in (root/'orbit.json').read_bytes()
        for flags in ([],['--send']):
            count=len(server.calls)
            proc=subprocess.run([sys.executable,'-c',WORKER,str(ROOT/'worker.py'),'--ticket',
                                 'chunked','--model-port',str(port),'--model-timeout',str(BUDGET),*flags],
                                input=grant['token']+'\n',capture_output=True,text=True,timeout=8,cwd=root)
            assert proc.returncode==1 and not proc.stdout and 'timed out' in proc.stderr
            assert SECRET not in proc.stderr and grant['token'] not in proc.stderr
            assert len(server.calls)==count+1
            assert api('owner-activity',{},owner)['replies_left']==1
            assert api('inbox',{},b['token'])[a['id']]['messages']==[]
        assert attempt('fast',True)=='sent'
        assert api('owner-activity',{},owner)['replies_left']==0
        assert api('inbox',{},b['token'])[a['id']]['messages'][0]['text']=='Fast reply'

    check_timeout(server,lambda:decide('chunked',{},port,timeout=BUDGET))
    # A slow request must interrupt only its own connection.
    server.started.clear()
    server.closed.clear()
    infer=partial(generate,profile={},history=[dict(role='user',content='Hi')],port=port)
    with ThreadPoolExecutor(max_workers=2) as pool:
        delayed=pool.submit(infer,'fixed',timeout=0.4)
        assert server.started.wait(1)
        assert pool.submit(infer,'fast',timeout=1).result(timeout=2)=='Fast reply'
        assert isinstance(delayed.exception(timeout=2),ModelTimeout)
        assert server.closed.wait(1)

    # Confirm that a timeout exits the conversation trial, closes its child
    # HTTP server and removes the temporary database before reporting failure.
    children=[]
    popen=subprocess.Popen
    def track(*args,**kwargs):
        child=popen(*args,**kwargs)
        children.append((child,Path(kwargs['cwd'])))
        return child
    log=[]
    with patch('local_trial.subprocess.Popen',side_effect=track):
        assert not local_trial.trial('chunked',port,True,log.append,timeout=BUDGET)
    assert len(children)==1
    assert all(child.poll() is not None and not folder.exists() for child,folder in children)
    assert 'timed out' in str(log) and SECRET not in str(log)

    args=['--model','fixed','--model-port',str(port),'--model-timeout',str(BUDGET)]
    for mode,code in [([],1),(['--challenge'],8),(['--conversation','--show-chat'],1)]:
        count=len(server.calls)
        proc=subprocess.run([sys.executable,str(ROOT/'check_local.py'),*args,*mode],
            capture_output=True,text=True,cwd=root,timeout=8,env=dict(os.environ,HOME=str(root)))
        assert proc.returncode==code and not proc.stderr,proc
        assert 'timed out' in proc.stdout and SECRET not in proc.stdout
        assert len(server.calls)==count+1
    count=len(server.calls)
    for invalid in ('0','-1','nan','inf','601'):
        proc=subprocess.run([sys.executable,str(ROOT/'check_local.py'),*args[:-1],invalid],
                            capture_output=True,cwd=root,timeout=5)
        assert proc.returncode==2
    assert len(server.calls)==count
    def dispatch(script,*params):
        if script=='check_local.py':
            assert params[params.index('--model-timeout')+1]==str(BUDGET)
            if '--challenge' in params:
                return readiness.execute(script,*params)
            assert '--conversation' not in params
        return 0
    report=readiness.assess('chunked',port,dispatch,challenge=True,timeout=BUDGET)
    assert report['challenge_failure']=='local model timed out'
    assert report['challenge_failure_stage']=='Multilingual conversation'
    assert report['checks']['configured_endpoint_conversation']=='skipped'
    assert all(path=='/v1/chat/completions' and auth is None and 'worker.' not in str(body)
               for path,auth,body in server.calls)
    assert not server.overruns


if __name__=='__main__':
    with TemporaryDirectory() as folder, ThreadingHTTPServer(('127.0.0.1',0),TricklingModel) as server:
        server.daemon_threads=False
        server.calls=[]
        server.overruns=[]
        server.started=threading.Event()
        server.closed=threading.Event()
        thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':0.05})
        thread.start()
        try:
            run(Path(folder),server)
        finally:
            server.shutdown()
            thread.join()
    assert not thread.is_alive() and not server.overruns
    print('Passed local model deadlines, slow headers and bodies, isolated cancellation, pass accounting and cleanup.')
