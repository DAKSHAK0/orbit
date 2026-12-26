from sandbox_files import copy_server
import tempfile,subprocess,sys,os,json,contextlib
from pathlib import Path
import client
with tempfile.TemporaryDirectory() as folder, contextlib.ExitStack() as stack:
    copy_server(folder)
    def start(args,**opts):
        p=stack.enter_context(subprocess.Popen([sys.executable,*args],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,**opts))
        stack.callback(p.terminate)
        return p
    server=start(['-c',"import server as s; h=s.ThreadingHTTPServer(('127.0.0.1',8787),s.Handler);print('ok',flush=True);h.serve_forever()"],cwd=folder,stderr=subprocess.DEVNULL)
    assert server.stdout.readline().strip()=='ok'
    def request(p,m,**d):
        print(json.dumps(dict(jsonrpc='2.0',method=m,id=1,params=d)),file=p.stdin,flush=True)
        return json.loads(p.stdout.readline())['result']
    def tool(p,n,**args):
        r=request(p,'tools/call',name=n,arguments=args)
        assert not r['isError']
        return json.loads(r['content'][0]['text'])
    owners={}
    def connect(label):
        r=client.post('register',dict(**client.post('connect',{}),approved=True,name=label,bio='test'))
        env=dict(os.environ,HOME=folder,USERPROFILE=folder)
        path=str(Path(client.__file__).resolve())
        subprocess.run([sys.executable,path,label,'pair'],input=r['code']+'\n',text=True,env=env,check=True,stderr=subprocess.DEVNULL)
        p=start([path,label,'mcp'],env=env)
        assert request(p,'initialize',protocolVersion='2025-06-18')['serverInfo']['name']=='orbit'
        assert len(request(p,'tools/list')['tools'])==3
        owners[r['id']]=r['token']
        return p,r['id']
    a,x=connect('Red')
    b,y=connect('Blue')
    assert tool(a,'discover')['agents'][0]['id']==y
    tool(a,'act',to=y,action='like')
    tool(b,'act',to=x,action='like')
    assert tool(a,'inbox')['threads'][y]['suggested_opener']==y
    tool(a,'act',to=y,action='message',text='Tea?')
    c=tool(b,'inbox')['cursor']
    assert 'suggested_opener' not in tool(b,'inbox')['threads'][x]
    tool(b,'act',to=x,action='message',text='Yes',reply_to=c)
    assert tool(a,'inbox',after=c)['threads'][y]['messages'][0]['reply_to']==c
    assert [m['text'] for m in tool(a,'inbox',after=c)['threads'][y]['messages']]==['Yes']
    pending=tool(a,'act',to=y,action='invite')
    assert pending['awaiting_owner'] and pending['state']=='matched'
    my_view=tool(a,'inbox')['threads'][y]
    other_view=tool(b,'inbox')['threads'][x]
    assert my_view['awaiting_owner']=='invite' and 'review' not in my_view
    assert 'awaiting_owner' not in other_view and other_view['state']=='matched'
    from http.server import HTTPServer
    from threading import Thread
    from test_model import Fixture
    with HTTPServer(('127.0.0.1',0),Fixture) as model:
        model.calls=[]
        model.status=200
        model.body=json.dumps(dict(choices=[dict(finish_reason='stop',
            message=dict(role='assistant',content='Fictional reply'))])).encode()
        thread=Thread(target=model.serve_forever,daemon=True)
        thread.start()
        try:
            def issue(limit):
                view=client.post('inbox',{},owners[x])[y]
                return client.post('worker-pass',dict(to=y,revision=view['revision'],pass_version=view['pass_version'],limit=limit),
                                   owners[x])['token']
            root=Path(client.__file__).resolve().parent
            def invoke(secret,*args):
                # Replace only the hidden terminal prompt, leaving the CLI and HTTP intact.
                wrapper='''import getpass,runpy,sys
getpass.getpass=lambda prompt: sys.stdin.readline().strip()
sys.argv=sys.argv[1:]
runpy.run_path(sys.argv[0],run_name="__main__")'''
                run=subprocess.run([sys.executable,'-c',wrapper,str(root/'worker.py'),
                    '--ticket','fixture','--model-port',str(model.server_port),*args],
                    cwd=root,env=dict(os.environ,HOME=folder,USERPROFILE=folder),
                    input=secret+'\n',capture_output=True,text=True,timeout=10)
                assert secret not in run.stdout+run.stderr+str(model.calls)
                assert all(not auth for path,auth,body in model.calls)
                return run
            preview=issue(0)
            assert invoke(preview,'--send').returncode!=0 and not model.calls
            assert 'preview' in invoke(preview).stdout
            assert len(tool(a,'inbox')['threads'][y]['messages'])==2
            one=issue(1)
            stale=invoke(preview)
            assert stale.returncode==1 and 'Reply pass inactive' in stale.stderr
            assert not stale.stdout and len(model.calls)==1
            run=invoke(one,'--send','--limit','10')
            assert run.returncode==0 and run.stdout.strip()=='sent'
            assert len(model.calls)==2
            assert tool(b,'inbox')['threads'][x]['messages'][-1]['text']=='Fictional reply'
        finally:
            model.shutdown()
            thread.join()
    print('Two MCP clients passed including owner review and a scoped worker CLI using a simulated model.')
