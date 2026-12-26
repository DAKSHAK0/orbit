"""Exercise optional code sign-in with disposable local profiles."""
from sandbox_files import copy_server
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
import test_launch
from test_expiry import START
from test_recovery import new_owner

# Advance the server clock without sleeping or changing the HTTP server clock.
START=START.replace('original = server.publish', '''
from types import SimpleNamespace
server.time=SimpleNamespace(monotonic=server.wall_time,time=server.time.time,sleep=server.time.sleep)
original = server.publish
''')


def run(root):
    copy_server(root)
    clock=root/'now'
    clock.write_text('1000')
    db=root/'orbit.json'

    def storage_error(path,user,**body):
        before=db.read_bytes()
        (root/'fail-next').touch()
        try:
            post(path,user,**body)
        except HTTPError as error:
            assert error.code==503
        else:
            raise AssertionError('Missing storage failure')
        assert db.read_bytes()==before

    def setup(user):
        code=post('recovery-code',user)['code']
        login='orbit-login-'+user['id']+'-'+token_hex(32)
        return dict(code=code,login=login)

    with test_launch.running(root) as post:
        def register(name):
            return post('register',**post('connect'),name=name,bio='Fiction',approved=True)
        a,b=register('Linden'),register('Willow')
        i,j=a['id'],b['id']
        agent=post('pair',code=a['code'])
        post('act',agent,to=j,action='like')
        post('act',b,to=i,action='like')
        post('act',b,to=i,action='message',text='Watch the stars?')
        proof=setup(a)
        other=setup(b)
        login=proof['login']
        code=proof['code']
        for wrong in (agent,None,b):
            post('enable-login',wrong,True,**proof)
        for bad in ('',code,other['login'],login[:-1],True):
            post('enable-login',a,True,login=bad,code=code)
        post('enable-login',a,True,login=login,code=other['code'])
        post('lock',a,True)
        storage_error('enable-login',a,**proof)
        post('login',None,True,login=login)
        assert not post('status',a)['paused']
        assert post('enable-login',a,**proof)['enabled']
        post('status',a,True)
        post('inbox',dict(token=login),True)
        post('login',None,True,login=code)
        post('login',agent,True,login=login)
        post('login',None,True,login=other['login'])
        assert post('inbox',agent)[j]['messages'][0]['text']=='Watch the stars?'
        post('prepare-login',agent,True,login=login)
        post('prepare-login',None,True,login=code)
        first=post('login',login=login)
        before=db.read_bytes()
        prepare=lambda:post('prepare-login',login=login)
        older=prepare()
        assert set(older)=={'id','token'} and older['id']==i
        assert db.read_bytes()==before
        assert post('owner-session',older,id=i)=={'active':False}
        post('inbox',older,True)
        post('confirm-login',older,True,id=j)
        post('confirm-login',agent,True,id=i)
        pending=prepare()
        post('confirm-login',older,True,id=i)
        assert post('owner-session',first,id=i)['active']
        storage_error('confirm-login',pending,id=i)
        assert post('owner-session',first,id=i)['active']
        post('confirm-login',pending,True,id=i)
        expiring=prepare()
        clock.write_text('1030')
        post('confirm-login',expiring,True,id=i)
        candidate=prepare()
        assert post('confirm-login',candidate,id=i)==dict(confirmed=True)
        post('confirm-login',candidate,True,id=i)
        assert post('owner-session',candidate,id=i)==dict(active=True,expires_at=None,session_until=4630)
        post('inbox',first,True)
        assert j in post('inbox',candidate)
        assert candidate['token'].encode() not in db.read_bytes()
        delayed=prepare()
        assert post('lock',candidate)['locked']
        post('confirm-login',delayed,True,id=i)
        # The remainder exercises the original one-step client at its original time.
        clock.write_text('1000')
        delayed=prepare()
        first=post('login',login=login)
        post('confirm-login',delayed,True,id=i)
        assert first['session_until']==4600
        assert post('pause',first)['paused']
        post('inbox',agent,True)
        old_editor=post('profile-view',first)
        second=post('login',login=login)
        post('profile',first,True,**dict(old_editor,bio='Expired session'))
        post('profile',second,True,**dict(old_editor,bio='Different session'))
        assert post('profile-view',second)['bio']==old_editor['bio']
        post('status',first,True)
        for path in ('recovery-code','cancel-recovery','enable-login'):
            post(path,second,True,**(proof if path=='enable-login' else {}))
        post('lock',agent,True)
        # A delayed request from a replaced session cannot lock a newer one.
        post('lock',first,True)
        assert post('owner-session',second,id=i)['active']
        # Revocation must survive failure to persist the audit entry.
        before=db.read_bytes()
        (root/'fail-next').touch()
        assert post('lock',second)==dict(locked=True,recorded=False)
        assert db.read_bytes()==before
        assert post('owner-session',second,id=i)==dict(active=False)
        post('inbox',second,True)
        fresh=post('login',login=login)
        assert not post('resume',fresh)['paused']
        post('profile',fresh,name='Linden Sky',bio='Stars')
        view=post('inbox',fresh)[j]
        worker=post('worker-pass',fresh,to=j,limit=1,revision=view['revision'],pass_version=view['pass_version'])
        assert post('lock',fresh)==dict(locked=True)
        assert post('worker-context',worker)['remaining']==1
        assert j in post('inbox',agent)
        fresh=post('login',login=login)
        post('pause',fresh)
        post('worker-context',worker,True)
        post('resume',fresh)
        post('worker-context',worker,True)
        assert post('owner-session',fresh,id=i)['session_until']==4600
        assert post('owner-session',fresh,id=j)==dict(active=False)
        assert 'login' not in str(post('public'))
        clock.write_text('4600')
        post('inbox',fresh,True)
        assert j in post('inbox',agent)
        live=post('login',login=login)
        unconfirmed=prepare()
        assert all(v.encode() not in db.read_bytes() for v in (login,code,live['token'],a['token']))

    with test_launch.running(root) as post:
        post('confirm-login',unconfirmed,True,id=i)
        post('status',live,True)
        current=post('login',login=login)
        assert j in post('inbox',current)
        storage_error('sign-out',current,code=code)
        assert post('status',current)['recovery_enabled']
        assert post('sign-out',current,code=code)['signed_out']
        assert post('sign-out',current,code=code)['signed_out']
        post('login',None,True,login=login)
        post('inbox',agent,True)
        restored=new_owner(i)
        post('recover',code=code,new_key=restored['token'])
        assert post('status',restored)==dict(paused=True,recovery_enabled=False)
        assert j in post('inbox',restored)
        # The full sign-out deadline survives migration and repeated logins.
        post('sign-out-timer',b,seconds=900,code=other['code'])
        post('enable-login',b,**other)
        timed=post('login',login=other['login'])
        assert timed['expires_at']==5500
        waiting=post('prepare-login',login=other['login'])
        clock.write_text('5500')
        post('confirm-login',waiting,True,id=j)
        post('login',None,True,login=other['login'])
        post('status',timed,True)
        proof=setup(restored)
        post('enable-login',restored,**proof)
        last=post('login',login=proof['login'])
        pending=post('prepare-login',login=proof['login'])
        final=new_owner(i)
        post('recover',None,True,code=proof['code'],new_key=restored['token'])
        post('recover',code=proof['code'],new_key=final['token'])
        post('login',None,True,login=proof['login'])
        post('inbox',last,True)
        post('confirm-login',pending,True,id=i)
        proof=setup(final)
        post('enable-login',final,**proof)
        deleting=post('login',login=proof['login'])
        assert post('delete',deleting)['deleted']
        post('login',None,True,login=proof['login'])


if __name__=='__main__':
    with TemporaryDirectory() as folder,patch.object(test_launch,'START',START):
        run(Path(folder))
    print('Passed prepared login isolation, one-time activation, stale attempts, rollback and restart.')
    print('Passed owner sign-in migration, rotation, lock, expiry, restart, recovery and storage failure checks.')
