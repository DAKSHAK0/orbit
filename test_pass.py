"""Exercise a temporary worker pass with concurrent real HTTP clients."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from test_launch import running
import os
import subprocess
import sys


def run(root):
    copy_server(root)
    with running(root) as post:
        def register(name):
            return post('register',**post('connect'),approved=True,name=name,bio='Fiction')
        a,b,c=map(register,('June','May','April'))
        i,j,k=[u['id'] for u in (a,b,c)]
        agent=post('pair',code=a['code'])
        for peer in (b,c):
            post('act',peer,to=i,action='like')
            post('act',agent,to=peer['id'],action='like')
        post('act',c,to=i,action='message',text='Other chat')
        for n in range(10):
            post('act',b,to=i,action='message',text='Line '+str(n))
        def issue(limit=1):
            view=post('inbox',a)[j]
            return post('worker-pass',a,to=j,revision=view['revision'],pass_version=view['pass_version'],limit=limit)
        scope=post('worker-context',agent,to=j)
        assert [m['text'] for m in scope['messages']]==['Line '+str(n) for n in range(2,10)]
        assert set(scope)=={'me','peer','profile','state','revision','by','messages'}
        assert 'Other chat' not in str(scope) and 'April' not in str(scope)
        assert set(scope['profile'])=={'name','bio'}
        rev=scope['revision']
        version=post('inbox',a)[j]['pass_version']
        for limit in (-1,2,4,True,'3',None):
            post('worker-pass',a,True,to=j,limit=limit,revision=rev,pass_version=version)
        post('worker-pass',agent,True,to=j,limit=1,revision=rev,pass_version=version)
        post('worker-pass',a,True,to=j,limit=1,revision='stale',pass_version=version)
        preview=issue(0)
        assert preview['expires_in']==600
        assert post('worker-context',preview)==dict(scope,remaining=0)
        for path in ('inbox','status','pause','recovery-code','worker-pass','worker-revoke','delete'):
            post(path,preview,True)
        post('worker-context',preview,True,to=k)
        def reply():
            latest=post('inbox',a)[j]
            seq=latest['messages'][-1]['seq']
            return dict(to=j,action='message',text='Hi',expected_state=latest['state'],
                        expected_seq=seq,reply_to=seq,expected_revision=latest['revision'])
        msg=reply()
        post('act',preview,True,**msg)
        one=issue()
        post('worker-context',preview,True)
        for change in (dict(to=k),dict(action='end'),dict(action='invite'),dict(expected_seq=0),
                       dict(expected_revision='old'),dict(reply_to=None)):
            post('act',one,True,**{**msg,**change})
        assert post('worker-context',one)['remaining']==1
        def send(_):
            return post('act',one,'either',**msg)
        with ThreadPoolExecutor(max_workers=5) as pool:
            assert sum(bool(r) for r in pool.map(send,range(5)))==1
        post('worker-context',one,True)
        post('act',b,to=i,action='message',text='Next question')
        post('act',one,True,**reply())
        three=issue(3)
        for n in range(3):
            assert post('worker-context',three)['remaining']==3-n
            post('act',three,**reply())
            post('act',three,True,**reply())
            post('act',b,to=i,action='message',text='Response '+str(n))
        post('worker-context',three,True)
        active=issue()
        post('worker-revoke',a,to=j)
        post('worker-context',active,True)
        active=issue()
        post('pause',b)
        post('resume',b)
        post('worker-context',active,True)
        active=issue()
        post('revoke',a)
        post('worker-context',active,True)
        active=issue()
        post('profile',a,name='June',bio='New bio')
        post('worker-context',active,True)
        active=issue()
        assert active['token'] not in (root/'orbit.json').read_text()
        assert active['token'] not in str(post('inbox',a))
    with running(root) as post:
        post('worker-context',active,True)
        assert len(post('inbox',a)[k]['messages'])==1

    # Advance a fake monotonic clock only in a disposable interpreter.
    clock_test="""
import server as s
s.time.monotonic=lambda:100
a,b=list(s.agents)[:2]
t=s.worker_thread(a,b)
p=s.issue_pass(a,dict(to=b,limit=1,revision=t['revision'],pass_version=s.pass_version(a,b)),100)
s.time.monotonic=lambda:699.99
assert s.route('/worker-context',{},p['token'])['remaining']==1
s.time.monotonic=lambda:700
try: s.route('/worker-context',{},p['token'])
except ValueError: pass
else: raise AssertionError('expired pass accepted')
"""
    env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_')}
    subprocess.run([sys.executable,'-c',clock_test],cwd=root,env=env,check=True,timeout=5)


if __name__=='__main__':
    with TemporaryDirectory() as folder:
        run(Path(folder))
    print('Passed single-chat scope, expiry, reply budgets, concurrent writes, revocation and restart.')
