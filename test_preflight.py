"""Check the worker's first request and pass accounting in a disposable Orbit."""
from http.server import HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

import local_trial
from local_trial import join, sandbox
from sandbox_files import copy_server
from test_delivery import WORKER
from test_model_id import ROOT, Model, response, ABSENT, SWITCH, ALIAS, EXPECTED, DRAFT

BIO='Fictional private profile about polar lights'
CHAT='Which fictional moon is your favourite?'
PROBE='A postcard from the edge of an imaginary forest'
OK=response(EXPECTED,PROBE)
OBSERVE="""
original=server.transact
def observe(path,body,token):
    if path in ('/worker-context','/worker-current','/act'):
        with open('reads','a') as f:
            print(path,file=f)
    return original(path,body,token)
server.transact=observe
"""
# Simulate a successful probe that used the entire polling window.
EXPIRE="""
import time,model_http
original=model_http.local_response
clock=time.monotonic
def expire(*args,**kwargs):
    result=original(*args,**kwargs)
    time.monotonic=lambda:clock()+601
    return result
model_http.local_response=expire
"""


class LocalModel(Model):
    def do_POST(self):
        hook,self.server.hook=self.server.hook,None
        if hook:
            hook()
        super().do_POST()


def exercise(root,model,api):
    env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_') and k!='OPENAI_API_KEY'}
    env.update(HOME=str(root),USERPROFILE=str(root))
    first,a=join(api,'Lyra',BIO)
    second,b=join(api,'Juno','Imaginary nocturnal maps')
    owner=api('login',dict(login=first['login']))['token']
    other=api('login',dict(login=second['login']))['token']
    for actor,peer in ((b,a),(a,b)):
        api('act',dict(action='like',to=peer['id']),actor['token'])
    api('act',dict(action='message',to=a['id'],text=CHAT),b['token'])
    folder=root/'.orbit-local'
    folder.mkdir(exist_ok=True)
    (folder/'aster.json').write_text(json.dumps(a))

    def issue(limit=1):
        view=api('inbox',{},owner)[b['id']]
        return api('worker-pass',dict(to=b['id'],revision=view['revision'],
                   pass_version=view['pass_version'],limit=limit),owner)['token']

    def messages():
        return [m['text'] for m in api('inbox',{},other)[a['id']]['messages']]

    def invoke(rows,code=0,*,paired=False,send=True,hook=None,expired=False,pin=True):
        log=root/'reads'
        log.write_text('')
        model.calls=[]
        model.queue=list(rows)
        model.hook=hook
        script=WORKER.replace('runpy.run_path',EXPIRE+'runpy.run_path') if expired else WORKER
        target=['aster',b['id'],ALIAS] if paired else ['--ticket',ALIAS]
        cmd=[sys.executable,'-c',script,str(ROOT/'worker.py'),*target,'--preflight',
             '--model-port',str(model.server_port)]
        if pin:
            cmd+=['--expect-model',EXPECTED]
        if send:
            cmd+=['--send','--limit','1']
        result=subprocess.run(cmd,input='' if paired else token+'\n',text=True,capture_output=True,
                              cwd=root,env=env,timeout=12)
        output=result.stderr+result.stdout
        assert result.returncode==code and 'Traceback' not in output,output
        assert all(v not in output for v in (PROBE,DRAFT,SWITCH,token,a['token'],BIO,CHAT))
        assert not model.queue and len(model.calls)==len(rows)
        for path,auth,body in model.calls:
            assert path=='/v1/chat/completions' and auth is None and body['model']==ALIAS
            assert all(v not in str(body) for v in (token,a['token'],owner,other,EXPECTED))
        first=model.calls[0][2]
        assert all(v not in str(first) for v in (BIO,CHAT,a['id'],b['id'],'Lyra','Juno'))
        assert len(first['messages'])==2
        assert json.loads(first['messages'][1]['content'])==dict(
            profile=dict(name='Robin',bio='I paint imaginary landscapes.'),
            message='What would you put on a postcard?')
        if len(rows)>1:
            assert BIO in str(model.calls[1]) and CHAT in str(model.calls[1])
            assert PROBE not in str(model.calls[1])
        if 'No chat requested' in output:
            assert not log.read_text() and not result.stdout
        else:
            assert log.read_text().startswith('/worker-context')
        if 'repeated the preflight reply' in output:
            assert not result.stdout and '/act' not in log.read_text()
            assert output.strip()==('Stopped. The model repeated the preflight reply. '
                                   'No reply was sent or displayed on this turn.')
        return output

    token=issue()
    activity=api('owner-activity',{},owner)
    for row,code in [(response(ABSENT,DRAFT),9),(response(SWITCH,DRAFT),9),
                     (b'not-json',1),(response(EXPECTED,'  '),1),
                     (response(EXPECTED,'<think>'+DRAFT),1)]:
        for paired in (True,False):
            assert 'No chat requested' in invoke([row],code,paired=paired)
    assert 'No chat requested' in invoke([OK],1,expired=True)
    model.status=503
    assert 'No chat requested' in invoke([OK],1,send=False)
    model.status=200
    assert not api('worker-passes',{},owner)[b['id']]['opened']
    assert api('owner-activity',{},owner)==activity and messages()==[CHAT]

    assert 'inactive' in invoke([OK],1,hook=lambda:api('worker-revoke',dict(to=b['id']),owner))
    assert 'stopped' in invoke([OK],paired=True,hook=lambda:api('pause',{},other))
    api('resume',{},other)
    assert 'Preview only' in invoke([response(ABSENT,PROBE),response(ABSENT,'Preview only')],
                                    paired=True,send=False,pin=False)
    token=issue()
    # A model returning a cached test response must never reach preview or /act.
    for paired in (False,True):
        for send in (False,True):
            for candidate in (PROBE, '  '+PROBE.upper().replace(' ',' \t\n ')+'  '):
                assert 'repeated the preflight reply' in invoke(
                    [OK,response(EXPECTED,candidate)],1,paired=paired,send=send)
                assert messages()==[CHAT] and api('owner-activity',{},owner)['replies_left']==1
                assert PROBE.lower().encode() not in (root/'orbit.json').read_bytes().lower()
    assert api('worker-passes',{},owner)[b['id']]['opened']
    assert 'repeated the preflight reply' in invoke(
        [response(ABSENT,'Café über Straße 🌙'),response(ABSENT,'ＣＡＦＥ\u0301 ÜBER STRASSE 🌙')],
        1,pin=False)
    # Only the matching reply is withheld. Preserve meaningful differences.
    assert 'Moonlight!' in invoke([response(EXPECTED,'Moonlight'),response(EXPECTED,'Moonlight!')],
                                  send=False)
    assert 'model ID' in invoke([OK,response(SWITCH,PROBE)],9)
    assert 'model ID' in invoke([OK,response(SWITCH,DRAFT)],9)
    assert api('worker-passes',{},owner)[b['id']]['opened']
    assert 'Draft only' in invoke([OK,response(EXPECTED,'Draft only')],send=False)
    assert api('owner-activity',{},owner)['replies_left']==1 and messages()==[CHAT]
    assert 'sent' in invoke([OK,response(EXPECTED,'A little blue moon')])
    assert messages()==[CHAT,'A little blue moon']
    assert api('owner-activity',{},owner)['replies_left']==0
    # Exercise a later turn on the same pass. Only replace the polling sleep
    # in the disposable child. The peer replies via the ordinary local API.
    api('act',dict(action='message',to=a['id'],text='Where next?'),b['token'])
    token=issue(3)
    script=WORKER.replace('runpy.run_path',"""
import time,client,json
def peer_turn(delay):
    peer,key=json.loads(sys.stdin.readline())
    client.post('act',dict(action='message',to=peer,text='And after that?'),key)
time.sleep=peer_turn
runpy.run_path""")
    model.queue=[OK,response(EXPECTED,'The violet crater'),OK]
    model.calls=[]
    result=subprocess.run([sys.executable,'-c',script,str(ROOT/'worker.py'),'--ticket',ALIAS,
                           '--model-port',str(model.server_port),'--preflight','--send','--limit','2'],
                          input=token+'\n'+json.dumps([a['id'],b['token']])+'\n',
                          text=True,capture_output=True,cwd=root,env=env,timeout=12)
    assert result.returncode==1 and result.stdout=='sent\n'
    assert 'repeated the preflight reply' in result.stderr and PROBE not in result.stderr
    assert not model.queue and len(model.calls)==3
    assert 'And after that?' in str(model.calls[-1])
    assert all(PROBE not in str(call) for call in model.calls)
    assert messages()==[CHAT,'A little blue moon','Where next?','The violet crater','And after that?']
    assert api('owner-activity',{},owner)['replies_left']==2
    assert PROBE.encode() not in (root/'orbit.json').read_bytes()


if __name__=='__main__':
    with TemporaryDirectory() as folder, HTTPServer(('127.0.0.1',0),LocalModel) as model:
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
    print('Passed worker preflight isolation, duplicate draft protection, deadlines, pause, revocation, model switches and reply accounting.')
