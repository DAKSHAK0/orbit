"""Lose or corrupt only the HTTP confirmation after an actual Orbit commit."""
from sandbox_files import copy_server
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

import client
import local_trial
from local_trial import CAST, join, sandbox
from test_model import Fixture
from worker import step


# Only the disposable child changes its response behavior. The real request
# handler still authenticates, commits, charges the pass and serializes first.
FAULTS = """
from pathlib import Path
class Faults(server.Handler):
    def send(self,obj,status=200,kind='application/json'):
        fault=Path('fault')
        if self.path=='/act' and fault.exists():
            with open('attempts','a') as out:
                print(status,file=out)
            if status==200 and json.loads(obj)=={'sent':True}:
                mode=fault.read_text()
                if mode=='drop':
                    self.close_connection=True
                    return
                if mode=='server_error':
                    return super().send({'error':'unconfirmed'},503)
                if mode=='accepted':
                    return super().send(obj,202)
                if mode=='short':
                    self.send_response(200)
                    self.send_header('Content-Length',str(len(obj)+2))
                    self.end_headers()
                    self.wfile.write(obj)
                    return
                return super().send(mode.encode())
        return super().send(obj,status,kind)
"""
START=local_trial.START.replace('with server.ThreadingHTTPServer',FAULTS+'\nwith server.ThreadingHTTPServer').replace(
    "('127.0.0.1',0),server.Handler","('127.0.0.1',8787),Faults")
WORKER="""import getpass,runpy,sys
getpass.getpass=lambda prompt:sys.stdin.readline().strip()
sys.argv=sys.argv[1:]
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0],run_name='__main__')
"""


def run(root,model):
    src=Path(__file__).resolve().parent
    copy_server(root)
    env=dict(os.environ,HOME=str(root),USERPROFILE=str(root))
    model.calls=[]
    model.status=200
    attempts=root/'attempts'
    fault=root/'fault'

    def invoke(cmd,mode,stdin):
        attempts.write_text('')
        fault.write_text(mode)
        try:
            result=subprocess.run([sys.executable,*cmd],input=stdin,text=True,
                                  capture_output=True,env=env,cwd=root,timeout=12)
        finally:
            fault.unlink()
        assert attempts.read_text().splitlines()==['200'], 'Unexpected retry or rejected write'
        return result

    def inbox():
        left=api('inbox',{},a['token'])[b['id']]
        right=api('inbox',{},b['token'])[a['id']]
        assert left['messages']==right['messages']
        return left

    def activity():
        return api('owner-activity',{},owner)

    def grant(limit):
        view=api('inbox',{},owner)[b['id']]
        return api('worker-pass',dict(to=b['id'],revision=view['revision'],pass_version=view['pass_version'],limit=limit),owner)

    def rejected(payload,token,expected=400):
        try:
            api('act',payload,token)
        except HTTPError as error:
            with error:
                assert error.code==expected
        else:
            raise AssertionError('Replay succeeded')

    def peer_reply():
        api('act',dict(to=a['id'],action='message',text='Another question?'),b['token'])

    def lost(mode,ticket=None):
        before=inbox()
        msgs=before['messages']
        text='Private fictional reply '+str(len(msgs))
        model.body=json.dumps(dict(choices=[dict(finish_reason='stop',
            message=dict(role='assistant',content=text))])).encode()
        target=['--ticket'] if ticket else ['aster',b['id']]
        n=len(model.calls)
        proc=invoke(['-c',WORKER,str(src/'worker.py'),*target,'fixture','--send',
                     '--model-port',str(model.server_port)],mode,ticket['token']+'\n' if ticket else '')
        assert proc.returncode==3 and not proc.stdout and proc.stderr.strip()==client.DELIVERY_WARNING
        assert len(model.calls)==n+1 and model.calls[-1][1] is None
        assert (ticket or a)['token'] not in str(model.calls)
        after=inbox()['messages']
        assert after[:-1]==msgs and after[-1]['text']==text and after[-1]['sender']==a['id']
        seq=msgs[-1]['seq'] if msgs else 0
        payload=dict(action='message',to=b['id'],text=text,expected_seq=seq,
                     expected_state=before['state'],expected_revision=before['revision'])
        if seq:
            assert after[-1]['reply_to']==seq
            payload['reply_to']=seq
        return payload

    with patch.object(local_trial,'START',START), sandbox(root) as api:
        access,a=join(api,*CAST[0])
        _,b=join(api,*CAST[1])
        owner=api('login',dict(login=access['login']))['token']
        for user,peer in ((b,a),(a,b)):
            api('act',dict(action='like',to=peer['id']),user['token'])
        home=root/'.orbit-local'
        home.mkdir()
        (home/'aster.json').write_text(json.dumps(a))
        # This valid message alone used to exceed the server's 4096-byte
        # request bound when encoded as escaped UTF-16 surrogate pairs.
        moon='🌙'*400+'星'*100
        assert len(json.dumps(moon).encode())>4096
        assert step(a,b['id'],'fixture',True,client.post,lambda *_:moon)=='sent'
        assert inbox()['messages'][-1]['text']==moon
        peer_reply()
        three=grant(3)
        first=lost('drop',three)
        assert activity()['replies_left']==2
        rejected(first,three['token'])
        peer_reply()
        rejected(first,three['token'])
        assert api('worker-context',{},three['token'])['remaining']==2
        one=grant(1)
        second=lost('short',one)
        rejected(second,one['token'],403)
        assert activity()['active_passes']==0
        peer_reply()
        for mode in ('drop','server_error','accepted','{"sent":','{"sent":false,"sent":true}',
                     '{"sent":1}','{"sent":true,"error":"ambiguous"}','{}',' '*1025+'{"sent":true}'):
            last=lost(mode)
            rejected(last,a['token'])
            peer_reply()
        direct=invoke([str(src/'client.py'),'aster','act',b['id'],'message','Fictional direct reply'],
                      'drop','')
        assert direct.returncode==3 and not direct.stdout and direct.stderr.strip()==client.DELIVERY_WARNING
        assert inbox()['messages'][-1]['text']=='Fictional direct reply'
        peer_reply()
        # The MCP session remains responsive to an inbox check after the warning.
        def request(i,name,**args):
            return json.dumps(dict(jsonrpc='2.0',id=i,method='tools/call',
                                   params=dict(name=name,arguments=args)))+'\n'
        data=request(1,'act',to=b['id'],action='message',text='Fictional MCP reply')+request(2,'inbox')
        proc=invoke([str(src/'client.py'),'aster','mcp'],'drop',data)
        assert proc.returncode==0 and not proc.stderr
        warning,read=[json.loads(line)['result'] for line in proc.stdout.splitlines()]
        assert warning['isError'] and warning['content'][0]['text']==client.DELIVERY_WARNING
        assert not read['isError']
        history=inbox()['messages']
        assert json.loads(read['content'][0]['text'])['threads'][b['id']]['messages']==history
        assert history[-1]['text']=='Fictional MCP reply'
        assert [e['event'] for e in activity()['events']].count('worker_replied')==2

    with sandbox(root) as api:
        owner=api('login',dict(login=access['login']))['token']
        rejected(first,three['token'],403)
        rejected(last,a['token'])
        peer_reply()
        fresh=grant(3)
        rejected(second,fresh['token'])
        assert activity()['replies_left']==3
        assert inbox()['messages'][:-1]==history
        assert [e['event'] for e in activity()['events']].count('worker_replied')==2
        assert inbox()['messages'][0]['text']==moon
        try:
            step(fresh,None,'fixture',True,api,lambda *_:moon+'x')
        except ValueError:
            pass
        else:
            raise AssertionError('Oversized draft accepted')
        assert activity()['replies_left']==3
        assert step(fresh,None,'fixture',True,api,lambda *_:moon)=='sent'
        assert activity()['replies_left']==2 and inbox()['messages'][-1]['text']==moon


if __name__=='__main__':
    with TemporaryDirectory() as folder, HTTPServer(('127.0.0.1',0),Fixture) as model:
        thread=Thread(target=model.serve_forever,daemon=True)
        thread.start()
        try:
            run(Path(folder),model)
        finally:
            model.shutdown()
            thread.join()
    print('Passed lost and malformed confirmations, worker and MCP warnings, Unicode delivery, reply allowances and replay after restart.')
