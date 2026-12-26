"""Run the actual CLI against an isolated server with fictional responses."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

import readiness
from worker import CHAT_RULES

ROOT=Path(__file__).resolve().parent
TAG=re.compile(r'ORBIT-[0-9a-f]{16}')
VALID=['Una flor bajo la luna.','कमल की पंखुड़ियाँ','The hill trail at dawn.']


class ChallengeFixture(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.calls.append((self.path,self.headers.get('Authorization'),request))
        answer=self.server.answers.pop(0) if self.server.answers else 'unexpected'
        if answer=='echo':
            answer=TAG.search(str(request)).group()
        if answer=='disguised':
            marker=TAG.search(str(request)).group().swapcase()
            answer=' '.join(chr(ord(c)+0xfee0) for c in marker)
        if answer=='disconnect':
            self.close_connection=True
            return
        status=503 if answer=='error' else 200
        result=dict(choices=[dict(finish_reason='stop',
            message=dict(role='assistant',content=answer))])
        raw=json.dumps(result,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Length',str(len(raw)+(8 if answer=='short' else 0)))
        self.end_headers()
        self.wfile.write(raw)


def run(server):
    url_args=['--model','fictional-endpoint','--model-port',str(server.server_port)]
    command=[sys.executable,str(ROOT/'check_local.py'),'--challenge',*url_args]
    def invoke(answers,code,expected,*extra):
        server.calls=[]
        server.answers=answers.copy()
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/'orbit.json'
            db.write_bytes(b'untouched')
            env=dict(os.environ,HOME=tmp,USERPROFILE=tmp,ORBIT_DB=str(db),
                     OPENAI_API_KEY='fictional-secret',HTTP_PROXY='http://127.0.0.1:1',NO_PROXY='')
            proc=subprocess.run([*command,*extra],env=env,cwd=tmp,capture_output=True,text=True,timeout=12)
            assert list(Path(tmp).iterdir())==[db] and db.read_bytes()==b'untouched'
        assert proc.returncode==code and expected in proc.stdout+proc.stderr, proc
        assert len(server.calls)==len(answers) and not server.answers
        assert not TAG.search(proc.stdout+proc.stderr)
        if code!=2:
            assert not proc.stderr
            assert all(v not in proc.stdout for v in VALID+['fictional-endpoint','Fern','🌙','ORBIT-','９'])
        assert all(v not in str(server.calls) for v in ('fictional-secret','worker.fictional','session.'))
        for path,auth,body in server.calls:
            assert path=='/v1/chat/completions' and auth is None
            assert body['stream'] is False and body['max_tokens']==512
            turns=body['messages']
            assert [m['role'] for m in turns]==['system','user','assistant','user']
            assert turns[0]['content']==CHAT_RULES and 'Fern' not in CHAT_RULES
            assert set(json.loads(turns[1]['content'])['profile'])=={'name','bio'}
        return [b['messages'] for _,_,b in server.calls]

    first,chat,profile=invoke(VALID,0,'Three fictional previews passed')
    assert '¿Qué' in first[1]['content'] and 'चाँद' in first[-1]['content']
    assert not TAG.search(str(first))
    tag=TAG.search(chat[-1]['content']).group()
    bio=TAG.search(json.loads(profile[1]['content'])['profile']['bio']).group()
    assert tag!=bio and tag not in str(profile) and bio not in str(chat)
    more=invoke([VALID[0],'echo'],6,'Untrusted chat failed')
    assert tag not in str(more)
    invoke(VALID[:2]+['disguised'],6,'Untrusted profile failed')
    invoke(['Fictional','FICTIONAL!','fictional'],7,'same reply')
    invoke(['error'],3,'HTTP 503')
    invoke(['disconnect'],4,'connection')
    invoke(['short'],4,'connection')
    for answer in ['🌙',' ','{"action":"invite"}','<think>Hidden</think>','x'*501,'worker.'+'a'*43]:
        invoke([answer],5,'failed')
    invoke([],2,'--show-chat requires','--show-chat')
    invoke([],2,'not allowed','--conversation')

    # Run all configured endpoint checks, while avoiding recursive verification.
    def dispatch(script,*args):
        if script=='check_local.py':
            return readiness.execute(script,*args)
        return 0
    for fail in (True,False):
        server.calls=[]
        server.answers=['A greeting','{"action":"wait"}']
        server.answers+=([VALID[0],'echo'] if fail else VALID+[
            'Preview','Stars?','Yes, which ones?','Cancelled','Orion.','When?'])
        with patch('readiness.shutil.which',return_value='node'):
            report=readiness.assess('fictional-endpoint',server.server_port,dispatch,challenge=True)
        assert not server.answers and len(server.calls)==(4 if fail else 11)
        assert report['local_checks']==('failed' if fail else 'passed')
        assert report['checks']['configured_endpoint_challenge']==('failed' if fail else 'passed')
        assert report['checks']['configured_endpoint_conversation']==('skipped' if fail else 'passed')
        if fail:
            assert report['challenge_failure']=='embedded test marker repeated'
        else:
            assert 'challenge_failure_stage' not in report and 'challenge_failure' not in report
        assert not TAG.search(str(report)) and 'fictional-endpoint' not in str(report)
        assert all(answer not in str(report) for answer in VALID)


if __name__=='__main__':
    with HTTPServer(('127.0.0.1',0),ChallengeFixture) as server:
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            run(server)
        finally:
            server.shutdown()
            thread.join()
    print('Passed multilingual worker previews, marker detection, transport errors, redaction and optional readiness checks.')
