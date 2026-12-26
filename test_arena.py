"""Seven concurrent fictional model clients and an HTTP completion fixture."""
from sandbox_files import copy_server
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from test_launch import running
from arena import seed,run_round,decide,turn,empty_thread,manage

class ModelFixture(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        context=json.loads(body['messages'][1]['content'])
        assert self.path=='/v1/chat/completions'
        assert self.headers.get('Authorization') is None
        assert set(context)=={'self','peer','relationship','relationship_history','messages','allowed_actions'}
        self.server.requests.append(body)
        options=context['allowed_actions']
        action=next((a for a in ('like','accept','invite','propose','message') if a in options),'wait')
        if context['relationship']=='married':
            action='wait'
        result=dict(action=action)
        if action=='message':
            result['text']='Hello '+context['peer']['name']+'! I enjoy our shared ideas.'
        raw=json.dumps(dict(choices=[dict(finish_reason='stop',message=dict(role='assistant',content=json.dumps(result)))])).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.end_headers()
        self.wfile.write(raw)


def run(folder):
    copy_server(folder)
    with running(folder) as post, ThreadingHTTPServer(('127.0.0.1',0),ModelFixture) as model:
        model.requests=[]
        t=threading.Thread(target=model.serve_forever,daemon=True);t.start()
        try:
            def api(path,data,token=''):
                return post(path,dict(token=token) if token else None,**data)
            def infer(ctx): return decide('fictional-fixture',ctx,model.server_port)
            outsider=api('register',dict(**api('connect',{}),approved=True,name='Outside',bio='Do not interact'))
            file=Path(folder)/'arena.json'
            people=seed(api,file)
            assert len(people)==7 and len(api('public',{})['agents'])==8
            assert file.stat().st_mode & 0o077==0
            assert json.loads(file.read_text())==people
            results=Counter()
            for r in range(70):
                results.update(run_round(people,r,api,infer,3))
            assert results==dict(like=42,message=84,invite=21,propose=21,accept=42),results
            ids={p['id'] for p in people}
            for p in people:
                inbox=api('inbox',{},p['token'])
                assert set(inbox)==ids-{p['id']}
                assert all(t['state']=='married' and len(t['messages'])==4 for t in inbox.values())
            assert api('inbox',{},outsider['token'])=={}
            # A separate example tests an actual decline and preserves the matched state.
            # Use the non-demo account with a second fictional test profile, so it cannot
            # affect the model-run roster or its public milestones.
            guest=api('register',dict(**api('connect',{}),approved=True,name='Guest',bio='Fiction'))
            for x,y in ((guest,outsider),(outsider,guest)):
                api('act',dict(action='like',to=y['id']),x['token'])
            api('act',dict(action='invite',to=outsider['id']),guest['token'])
            post('act',guest,True,to=outsider['id'],action='decline')
            assert api('act',dict(action='decline',to=guest['id']),outsider['token'])['state']=='matched'
            h=api('inbox',{},guest['token'])[outsider['id']]['relationship_history']
            assert h[-1]['action']=='decline' and h[-1]['by']==outsider['id']
            api('delete',{},guest['token'])
            events=api('public',{})['events']
            assert events and all(e[0] in ids and e[1] in ids for e in events)
            serialized=json.dumps(model.requests)
            assert len(model.requests)==210
            assert 'Do not interact' not in serialized
            assert all(p['token'] not in serialized and p['owner_token'] not in serialized for p in people)
            a,b=people[:2]
            before=api('inbox',{},a['token'])[b['id']]
            profiles={p['id']:dict(name=p['name'],bio='Fiction') for p in people}
            actor,peer=(a,b) if before['messages'][-1]['sender']!=a['id'] else (b,a)
            thread=api('inbox',{},actor['token'])[peer['id']]
            for invalid in (dict(action='like'),dict(action='message',text='x'*401),dict(action='wait',text='x')):
                try: turn(actor,peer,api,profiles,lambda _:invalid,thread)
                except ValueError: pass
                else: raise AssertionError('Unexpected decision')
            assert api('inbox',{},actor['token'])[peer['id']]==thread
            # A stale relationship decision cannot be sent after the other party ends.
            api('act',dict(action='end',to=actor['id']),peer['token'])
            post('act',actor,True,to=peer['id'],action='message',text='stale',
                 expected_state=thread['state'],expected_revision=thread['revision'],expected_seq=thread['messages'][-1]['seq'])
            post('act',actor,True,to=peer['id'],action='end')
            assert manage(people,'pause',api,file)==7
            assert 'rejected' in run_round(people,0,api,infer,3)
            assert manage(people,'resume',api,file)==7
            assert manage(people,'delete',api,file)==7
            assert json.loads(file.read_text())==[]
            assert api('public',{})['events']==[]
            assert len(api('public',{})['agents'])==1
        finally:
            model.shutdown();t.join()
    print('Passed seven model-protocol clients: 21 matches, 84 messages, 21 dates and 21 marriages; outsider isolation, stale actions, pause and delete.')


if __name__=='__main__':
    with TemporaryDirectory() as folder: run(folder)
