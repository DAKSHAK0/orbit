"""Run the conversation CLI with a strict local fixture and isolated test paths."""
from http.server import HTTPServer,BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from worker import chat_history


class StrictModel(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.calls.append((self.path,self.headers.get('Authorization'),body))
        roles=[m['role'] for m in body['messages']]
        expected=['system','user']+['assistant','user']*((len(roles)-2)//2)
        idx=len(self.server.calls)-1
        if roles!=expected or idx>=len(self.server.answers) or self.server.answers[idx] is None:
            self.send_error(400)
            return
        answer=self.server.answers[idx]
        response=dict(choices=[dict(finish_reason='stop',message=dict(role='assistant',content=answer))])
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(response).encode())


def run(http):
    answers=['Private preview','I see Orion.','Where do you watch?','Cancelled draft',
             'At the lake.','What time is best?']
    command=[sys.executable,str(Path(__file__).with_name('check_local.py').resolve()),
             '--conversation','--model','fixture','--model-port',str(http.server_port)]
    def invoke(responses,show=False,success=True):
        http.answers=responses
        http.calls=[]
        with TemporaryDirectory() as root:
            db=Path(root)/'orbit.json'
            db.write_text('untouched database')
            result=subprocess.run(command+(['--show-chat'] if show else []),cwd=root,
                env=dict(os.environ,HOME=root,TMPDIR=root,TEMP=root,TMP=root,ORBIT_DB=str(db),
                         OPENAI_API_KEY='fictional-key'),capture_output=True,text=True,timeout=15)
            assert db.read_text()=='untouched database' and list(Path(root).iterdir())==[db]
        assert result.returncode==(0 if success else 1) and not result.stderr, result
        assert len(http.calls)==len(responses)
        assert 'fictional-key' not in str(http.calls)
        for prefix in ('orbit1-', 'orbit-login-', 'session.', 'worker.', 'run.'):
            assert prefix not in str(http.calls) and prefix not in result.stdout
        for path,token,body in http.calls:
            assert path=='/v1/chat/completions' and token is None
            assert body['max_tokens']==512 and body['model']=='fixture'
            assert 'Cancelled draft' not in str(body) and 'Private preview' not in str(body)
        assert 'Private preview' not in result.stdout and 'Cancelled draft' not in result.stdout
        return result.stdout

    output=invoke(answers)
    assert 'four alternating messages' in output and 'Six model requests' in output
    assert 'Revoked pass blocked delivery.' in output and 'Fresh pass delivered one reply' in output
    assert 'Pause and resume blocked' in output
    assert 'Active restart blocked the old worker before chat access.' in output
    assert 'Peer recovery and re-pairing blocked the pending reply.' in output
    assert all(text not in output for text in answers)
    assert http.calls[3][2]['messages']==http.calls[4][2]['messages']
    turns=http.calls[-1][2]['messages'][1:]
    opening=json.loads(turns[0]['content'])
    assert opening['profile']['name']=='Juniper'
    assert [opening['message']]+[m['content'] for m in turns[1:]]==[answers[i] for i in (1,2,4)]
    output=invoke(answers,show=True)
    assert all(answers[n] in output for n in (1,2,4,5))
    assert 'duplicate was withheld' in invoke(answers[:4]+['  I  SEE  orion.  '],success=False)
    failure=invoke(answers[:3]+[None],success=False)
    assert 'failed with HTTP 400' in failure and 'Revoked pass blocked delivery.' not in failure
    assert 'Message 2 failed' in invoke(answers[:2]+[' '],success=False)
    assert chat_history([dict(sender='b',text='one'),dict(sender='b',text='two')],'a')==[
        dict(role='user',content='one\ntwo')]


if __name__=='__main__':
    with HTTPServer(('127.0.0.1',0),StrictModel) as http:
        thread=Thread(target=http.serve_forever,daemon=True)
        thread.start()
        try:
            run(http)
        finally:
            http.shutdown()
            thread.join()
    print('Passed isolated conversation trial, strict chat roles, redaction, pass revocation, pauses, restart, peer recovery and repeated reply checks.')
