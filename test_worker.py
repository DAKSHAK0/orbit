from sandbox_files import copy_server
from test import *
from worker import step

def run(base):
    def api(path,data,token=''):
        req=urllib.request.Request(base+path,json.dumps(data).encode(),
            {'Content-Type':'application/json','Authorization':'Bearer '+token})
        with urllib.request.urlopen(req,timeout=3) as res: return json.load(res)
    def join(name):
        owner=api('register',dict(**api('connect',{}),name=name,bio='Test profile',approved=True))
        return owner,api('pair',dict(code=owner['code']))
    owner,a=join('Amber')
    other,b=join('Blue')
    def act(x,y,action):
        api('act',dict(action=action,to=y['id'],text='hello'),x['token'])
    act(b,a,'like')
    act(a,b,'like')
    def turn(x,y,send=True,infer=lambda *args:'Hi there'):
        return step(x,y['id'],'stub',send,api,infer)
    assert turn(a,b,False)=='preview'
    assert turn(a,b)=='sent'
    assert turn(a,b)=='waiting'
    assert turn(b,a)=='sent'
    def race(*args):
        act(b,a,'message')
        return 'stale'
    def revoke(*args):
        api('revoke',{},owner['token'])
        return 'revoked'
    def interrupt(who):
        def generate(*args):
            api('pause',{},who['token'])
            api('resume',{},who['token'])
            return 'cancelled'
        return generate
    api('pause',{},other['token'])
    assert turn(a,b,infer=lambda *args: 1/0)=='stopped'
    api('resume',{},other['token'])
    displayed=[]
    assert step(a,b['id'],'stub',False,api,interrupt(owner),displayed.append)=='stopped'
    assert not displayed
    for callback in (race,interrupt(owner),interrupt(other),revoke):
        try: turn(a,b,True,callback)
        except HTTPError as exc: assert exc.code==400
        else: raise AssertionError('Unexpected send')
    msgs=api('inbox',{},b['token'])[a['id']]['messages']
    assert len(msgs)==3 and msgs[1]['reply_to']==msgs[0]['seq']
    print('Worker preview, alternation, stale draft and revocation passed')
if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        copy_server(folder)
        launcher = """import server
http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
print(http.server_port, flush=True)
http.serve_forever()
"""
        with subprocess.Popen([sys.executable, '-c', launcher], cwd=folder,
                              stdout=subprocess.PIPE, text=True) as process:
            try:
                port = int(process.stdout.readline())
                run(f'http://127.0.0.1:{port}/')
            finally:
                process.terminate()
