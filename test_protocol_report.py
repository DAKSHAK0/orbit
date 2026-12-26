"""Run two local readiness probes against fictional loopback responses."""
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from time import sleep
from unittest.mock import patch
import io
import json
import os
import subprocess
import sys

import readiness
from check_local import ProbeStage, ProbeReason, ProbeFailure, protocol_json
from test_model_id import ALIAS, EXPECTED, SWITCH, DRAFT, DECISION, response

PRIVATE='worker.'+'p'*43
GREETING='Private fictional greeting'
STAGE='protocol_failure_stage'
REASON='protocol_failure_reason'


class Endpoint(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        body=self.rfile.read(int(self.headers['Content-Length']))
        self.server.calls.append((self.path,self.headers.get('Authorization'),body))
        mode=self.server.answers.pop(0) if self.server.answers else 'extra'
        if mode=='timeout':
            sleep(.45)
            return
        if mode=='disconnect':
            self.close_connection=True
            return
        raw={
            'chat':response(EXPECTED,GREETING),
            'decision':response(EXPECTED,DECISION),
            'switch':response(SWITCH,DRAFT),
            'invalid':response(EXPECTED,PRIVATE),
            'forbidden':response(EXPECTED,'{"action":"propose"}'),
            'truncated':response(EXPECTED,GREETING),
        }.get(mode,DRAFT.encode())
        self.send_response(503 if mode=='http' else 200)
        self.send_header('Content-Length',str(len(raw)+int(mode=='truncated')))
        self.send_header('X-Fixture',PRIVATE)
        self.end_headers()
        self.wfile.write(raw)


def private(text):
    assert not any(secret in text for secret in (ALIAS,EXPECTED,SWITCH,DRAFT,PRIVATE,GREETING,
                                                'postcard','allowed_actions','X-Fixture'))


def dispatch(script,*args):
    return readiness.execute(script,*args) if script=='check_local.py' else 0


def inspect(report,stage,reason):
    assert report['local_checks']=='failed'
    assert report[STAGE]==stage and report[REASON]==reason
    checks=report['checks']
    assert checks['configured_endpoint_protocol']=='failed'
    assert checks['configured_endpoint_conversation']==checks['configured_endpoint_challenge']=='skipped'
    assert 'conversation_failure_stage' not in report and 'challenge_failure' not in report
    for flags in ([],['--json']):
        out=io.StringIO()
        with patch.object(readiness,'assess',return_value=report),redirect_stdout(out):
            assert readiness.main(['--model',ALIAS,*flags])==1
        private(out.getvalue())
        assert stage in out.getvalue() and reason in out.getvalue()
        if flags:
            assert json.loads(out.getvalue())==report


def malformed():
    failure=ProbeFailure(ProbeStage.ARENA,ProbeReason.HTTP)
    record=protocol_json(failure).encode()
    success=protocol_json().encode()
    assert readiness.protocol_result(1,record+b'\r\n')==failure
    assert readiness.protocol_result(0,success+b'\r\n')==0
    for code,raw in [(0,b''),(0,success+b'\n'+PRIVATE.encode()),(0,record+b'\n'),
                     (1,b'\xff\n'),(1,record+b'\n\n'),(1,record+b'\n'+PRIVATE.encode()),
                     (1,record[:-1]+b',"extra":"field"}\n'),(9,record+b'\n')]:
        with patch.object(readiness.subprocess,'run') as child:
            child.return_value=subprocess.CompletedProcess([],code,stdout=raw,stderr=PRIVATE.encode())
            report=readiness.assess(ALIAS,runner=dispatch,challenge=True,expected_model=EXPECTED)
            assert child.call_count==1 and child.call_args.kwargs['stderr']==subprocess.DEVNULL
            inspect(report,'unavailable','unavailable')
    assert STAGE not in readiness.assess(runner=lambda *_:0)
    assert REASON not in readiness.assess(ALIAS,runner=lambda *_:0)


def exercise(server):
    for stage,prefix in [('Chat reply',[]),('Arena decision',['chat'])]:
        for mode,reason in [
            ('timeout','Local model timed out'),
            ('http','Endpoint returned an HTTP error'),
            ('disconnect','Connection failed or response was incomplete'),
            ('truncated','Connection failed or response was incomplete'),
            ('switch','Missing or unexpected model ID'),
            ('invalid','Invalid or unusable model output'),
            ('malformed','Invalid or unusable model output'),
            ('forbidden','Invalid or unusable model output'),
        ]:
            server.calls=[]
            server.answers=prefix+[mode]
            report=readiness.assess(ALIAS,server.server_port,dispatch,challenge=True,
                                    timeout=.2 if mode=='timeout' else 3,expected_model=EXPECTED)
            assert not server.answers and len(server.calls)==len(prefix)+1,(stage,mode)
            assert all(p=='/v1/chat/completions' and a is None and PRIVATE.encode() not in b
                       for p,a,b in server.calls)
            inspect(report,stage,reason)
            assert report['checks']['reported_model_id']==('failed' if mode=='switch' else 'incomplete')

    cmd=[sys.executable,'check_local.py','--json','--model',ALIAS,'--model-port',str(server.server_port),
         '--expect-model',EXPECTED]
    for rows,code in [(['chat','decision'],0),(['chat','switch'],9),(['http'],1)]:
        server.calls=[]
        server.answers=rows.copy()
        child=subprocess.run(cmd,capture_output=True,text=True,cwd=readiness.ROOT,timeout=8)
        assert child.returncode==code and not child.stderr and len(server.calls)==len(rows)
        private(child.stdout)
        summary=json.loads(child.stdout)
        if code:
            assert set(summary)=={'protocol',STAGE,REASON} and summary['protocol']=='failed'
        else:
            assert summary=={'protocol':'passed'}
    server.calls=[]
    for arg in ('--challenge','--conversation','--show-chat','--report-stage'):
        child=subprocess.run([*cmd,arg],capture_output=True,text=True,cwd=readiness.ROOT,timeout=8)
        assert child.returncode==2 and not child.stdout
        private(child.stderr)
    for script in ('check_local.py','readiness.py'):
        invalid=subprocess.run([sys.executable,script,'--json','--model',PRIVATE],
                               capture_output=True,text=True,cwd=readiness.ROOT,timeout=8)
        assert invalid.returncode==2 and not invalid.stdout
        private(invalid.stderr)
    assert not server.calls


if __name__=='__main__':
    with patch('readiness.shutil.which',return_value='node'),patch.dict(os.environ,OPENAI_API_KEY=PRIVATE):
        malformed()
        with ThreadingHTTPServer(('127.0.0.1',0),Endpoint) as server:
            server.daemon_threads=False
            thread=Thread(target=server.serve_forever,kwargs={'poll_interval':.05})
            thread.start()
            try:
                exercise(server)
            finally:
                server.shutdown()
                thread.join()
    print('Passed private chat and arena diagnostics, malformed records, exit codes and request limits.')
