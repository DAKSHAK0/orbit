"""Signed-out profiles must retain history but grant no session access."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from test_launch import running
from test_recovery import new_owner


def run(root):
    copy_server(root)
    with running(root) as post:
        def register(name):
            return post('register', **post('connect'), approved=True, name=name, bio='Fiction')
        original, peer, pending = map(register, ('Ash','Willow','Rain'))
        agent=post('pair',code=original['code'])
        i,j=original['id'],peer['id']
        post('act',agent,to=j,action='like')
        post('act',peer,to=i,action='like')
        post('act',agent,to=j,action='message',text='Hello from Ash')
        before=post('inbox',peer)[i]
        post('sign-out',original,True,code='not enabled')
        stale=post('recovery-code',original)['code']
        valid=post('prepare-recovery',original,replace=True)['code']
        assert post('confirm-recovery',original,code=valid,approved=True)['active']
        for invalid in ('',None,stale,peer['code'],original['code'],agent['token']):
            post('sign-out',original,True,code=invalid)
        for user in (agent,peer,None):
            post('sign-out',user,True,code=valid)
        assert post('inbox',agent)[j]['messages']==before['messages']
        assert not post('status',original)['paused']
        assert post('sign-out',original,code=valid)==dict(signed_out=True)
        for user in (original,agent):
            for path in ('inbox','status','resume','reissue','delete','recovery-code'):
                post(path,user,True)
        assert post('inbox',peer)[i]['paused']
        assert i in {a['id'] for a in post('public')['agents']}
        assert valid not in (root/'orbit.json').read_text()
        post('act',peer,True,to=i,action='message',text='While paused')
        pending_code=post('recovery-code',pending)['code']
        post('pause',pending)
        post('sign-out',pending,code=pending_code)
        replacement=new_owner(pending['id'])
        post('recover',code=pending_code,new_key=replacement['token'])
        post('resume',replacement)
        post('pair',reject=True,code=pending['code'])

    with running(root) as post:
        post('status',original,True)
        post('inbox',agent,True)
        assert post('sign-out',original,code=valid)==dict(signed_out=True)
        post('sign-out',peer,True,code=valid)
        restored=new_owner(i)
        post('recover',code=valid,new_key=restored['token'])
        assert post('status',restored)==dict(paused=True,recovery_enabled=False)
        post('sign-out',original,True,code=valid)
        post('resume',restored)
        assert post('inbox',restored)[j]['messages']==before['messages']
        post('inbox',agent,True)
        post('inbox',original,True)
        post('recover',reject=True,code=valid,new_key=new_owner(i)['token'])
        # If recovery is disabled concurrently, only one operation can win.
        code=post('recovery-code',restored)['code']
        revision=post('status',restored)['recovery_revision']
        with ThreadPoolExecutor(max_workers=2) as pool:
            sign_out=pool.submit(post,'sign-out',restored,'either',code=code)
            cancel=pool.submit(post,'cancel-recovery',restored,'either',recovery_revision=revision)
        assert bool(sign_out.result()) != bool(cancel.result())
        if sign_out.result():
            post('recover',code=code,new_key=new_owner(i)['token'])
        else:
            assert not post('status',restored)['recovery_enabled']


if __name__=='__main__':
    with TemporaryDirectory() as folder:
        run(Path(folder))
    print('Passed owner sign-out, recovery confirmation, concurrent cancellation and restart checks.')
