"""Owner recovery lifecycle with disposable identities and real HTTP requests."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from test_launch import running


def new_owner(i):
    return dict(id=i,token='owner-'+i+'-'+token_hex(32))


def run(folder):
    copy_server(folder)
    with running(folder) as post:
        def register(name, **kwargs):
            return post('register',**post('connect'),approved=True,name=name,bio='Test',**kwargs)
        original,peer=register('Mica'),register('Jade')
        demo=register('Demo',model_demo=True)
        paired=post('pair',code=original['code'])
        i,j=original['id'],peer['id']
        post('act',paired,to=j,action='like')
        post('act',peer,to=i,action='like')
        post('act',paired,to=j,action='message',text='Hello, Jade')
        before=post('inbox',peer)[i]
        for path in ('recovery-code','cancel-recovery'):
            for unauthorized in (None,paired,demo):
                post(path,unauthorized,True)
        first=post('recovery-code',original)['code']
        second=post('prepare-recovery',original,replace=True)['code']
        assert post('confirm-recovery',original,code=second,approved=True)['active']
        assert post('status',original)['recovery_enabled']
        revision=post('status',original)['recovery_revision']
        assert not post('cancel-recovery',original,recovery_revision=revision)['recovery_enabled']
        code=post('recovery-code',original)['code']
        assert 'recovery' not in str(post('public'))
        assert code not in str(post('inbox',peer))
        assert code not in (folder/'orbit.json').read_text()
        post('pair',reject=True,code=code)
        post('status',dict(token=code),True)
        for bad in (first,second,original['code'],peer['code'],paired['token'],original['token'],
                    code.replace(i,j,1),None,{},''):
            post('recover',reject=True,code=bad,new_key=new_owner(i)['token'])
        for bad in (None,'',new_owner(j)['token'],paired['token'],code,original['token']):
            post('recover',reject=True,code=code,new_key=bad)
        assert post('inbox',paired)[j]['messages']==before['messages']

    with running(folder) as post:
        def attempt(candidate):
            result=post('recover',reject='either',code=code,new_key=candidate['token'])
            if result:
                assert result==dict(id=i,paused=True)
                return candidate
        candidates=[new_owner(i) for _ in range(6)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            restored,=[r for r in pool.map(attempt,candidates) if r]
        for old in [original,paired]+[c for c in candidates if c!=restored]:
            post('inbox',old,True)
        assert post('status',restored)==dict(paused=True,recovery_enabled=False)
        after=post('inbox',restored)[j]
        assert after['messages']==before['messages'] and after['revision']!=before['revision']
        assert restored['token'] not in (folder/'orbit.json').read_text()
        post('resume',restored)
        post('inbox',paired,True)
        post('act',peer,True,to=i,action='message',text='stale',expected_state='matched',
             expected_revision=before['revision'],expected_seq=before['messages'][0]['seq'])
        post('act',peer,to=i,action='message',text='Welcome back')
        assert len(post('inbox',restored)[j]['messages'])==2
        # A previously issued but unused pairing code also becomes invalid.
        another=post('recovery-code',peer)['code']
        next_peer=new_owner(j)
        post('recover',code=another,new_key=next_peer['token'])
        post('resume',next_peer)
        post('pair',reject=True,code=peer['code'])
        fresh=post('pair',code=post('reissue',next_peer)['code'])
        assert len(post('inbox',fresh)[i]['messages'])==2

    with running(folder) as post:
        post('recover',reject=True,code=code,new_key=new_owner(i)['token'])
        post('status',original,True)
        assert not post('status',restored)['paused']
        last=post('recovery-code',restored)['code']
        post('delete',restored)
        post('recover',reject=True,code=last,new_key=new_owner(i)['token'])


if __name__=='__main__':
    with TemporaryDirectory() as folder:
        run(Path(folder))
    print('Passed one-time recovery, concurrent redemption, restart, owner rotation, pause and pairing invalidation.')
