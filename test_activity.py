"""Owner-only access history on disposable HTTP servers and simulated disk faults."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

import backup
import test_launch
from test_expiry import START


def run(root):
    copy_server(root)
    db=root/'orbit.json'
    clock=root/'now'
    clock.write_text('1000')

    def activity(user):
        return post('owner-activity',user)

    def events(user):
        return [e['event'] for e in activity(user)['events']]

    def fail(path,user=None,**body):
        before=db.read_bytes()
        (root/'fail-next').touch()
        try:
            post(path,user,**body)
        except HTTPError as error:
            assert error.code==503
        else:
            raise AssertionError('Expected storage failure')
        assert db.read_bytes()==before

    with test_launch.running(root) as post:
        draft=post('prepare-access')
        initial=post('confirm-access',**draft,approved=True,name='Nova',bio='Fiction')
        a=post('login',login=draft['login'])
        i=a['id']
        assert activity(a)['pairing_pending']
        agent=post('pair',code=initial['code'])
        assert events(a)==['paired','signed_in','registered']
        assert activity(a)['paired'] and not activity(a)['pairing_pending']
        fail('login',login=draft['login'])
        assert events(a)==['paired','signed_in','registered']
        def register(name):
            return post('register',**post('connect'),approved=True,name=name,bio='Fiction')
        b,c=register('Cedar'),register('Tulip')
        j,k=b['id'],c['id']
        for peer in (b,c):
            post('act',agent,to=peer['id'],action='like')
            post('act',peer,to=i,action='like')
            post('act',peer,to=i,action='message',text='Private fictional chat')

        def issue(owner,target,limit):
            view=post('inbox',owner)[target]
            return post('worker-pass',owner,to=target,revision=view['revision'],pass_version=view['pass_version'],limit=limit)

        preview=issue(a,k,0)
        grant=issue(a,j,3)
        outside=issue(b,i,1)
        for user in (None,agent,preview,grant):
            post('owner-activity',user,True)
            post('worker-revoke-all',user,True)
        post('owner-activity',b,True,id=i)
        post('worker-revoke-all',b,True,id=i)
        assert activity(a)['active_passes']==2 and activity(a)['replies_left']==3
        assert activity(b)['active_passes']==1
        view=post('inbox',a)[j]
        fail('worker-pass',a,to=j,revision=view['revision'],pass_version=view['pass_version'],limit=1)
        assert activity(a)['replies_left']==3
        fail('worker-context',grant)
        assert 'pass_opened' not in events(a)
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert all(p['remaining']==3 for p in pool.map(lambda _:post('worker-context',grant),range(4)))
        assert events(a).count('pass_opened')==1
        thread=post('inbox',a)[j]
        seq=thread['messages'][-1]['seq']
        reply=dict(action='message',to=j,text='Private worker draft',expected_seq=seq,
                   expected_revision=thread['revision'],expected_state='matched',reply_to=seq)
        fail('act',grant,**reply)
        assert 'worker_replied' not in events(a)
        post('act',grant,**reply)
        assert events(a)[0]=='worker_replied' and activity(a)['replies_left']==2
        log=activity(a)
        assert all(set(e)=={'at','event'} and e['at']==1000 for e in log['events'])
        assert all(secret not in json.dumps(log) for secret in (
            i,j,k,'Cedar','Tulip','Private',agent['token'],grant['token'],draft['login'],draft['recovery']))
        for view in (post('public'),post('inbox',agent),post('worker-context',preview),post('inbox',b)):
            assert '_access_log' not in str(view) and 'worker_replied' not in str(view)
        assert 'worker_replied' not in events(b)
        assert post('worker-revoke-all',a)['revoked']
        assert activity(a)['active_passes']==0 and events(a)[0]=='all_passes_revoked'
        for user in (preview,grant):
            post('worker-context',user,True)
        post('worker-context',outside)
        post('inbox',agent)
        assert activity(a)['paired']
        # Peer pause quietly invalidates the grant without revealing who paused.
        old=issue(a,k,1)
        post('pause',c)
        post('resume',c)
        assert activity(a)['active_passes']==0
        post('worker-context',old,True)
        revoked=issue(a,j,1)
        (root/'fail-next').touch()
        assert post('worker-revoke-all',a)=={'revoked':True,'recorded':False}
        post('worker-context',revoked,True)
        assert activity(a)['active_passes']==0
        assert events(a)[0]=='one_reply_granted'
        fail('pause',a)
        assert 'paused' not in events(a)
        post('pause',a)
        post('pause',a)
        assert events(a).count('paused')==1 and activity(a)['paused']
        post('resume',a)
        post('resume',a)
        assert events(a).count('resumed')==1
        post('lock',a)
        post('owner-activity',a,True)
        a=post('login',login=draft['login'])
        assert events(a)[:2]==['signed_in','locked']
        (root/'fail-next').touch()
        assert post('lock',a)=={'locked':True,'recorded':False}
        post('owner-activity',a,True)
        a=post('login',login=draft['login'])
        post('sign-out-timer',a,code=draft['recovery'],seconds=900)
        clock.write_text('1900')
        post('owner-activity',a,True)
        newer=post('prepare-access',code=draft['recovery'])
        post('confirm-access',**newer,approved=True)
        a=post('login',login=newer['login'])
        assert events(a)[:4]==['signed_in','owner_recovered','automatic_sign_out','timer_set']
        assert not activity(a)['paired']
        assert activity(a)['events'][0]['at']==1900
        post('resume',a)
        new=post('reissue',a)
        post('pair',code=new['code'])
        issue(a,j,0)
        before=events(a)
        assert activity(a)['active_passes']==1
        snapshot=root/'history.json'
        backup.create(db,snapshot)
        assert '_access_log' not in snapshot.read_text() and 'pass_opened' not in snapshot.read_text()
    with test_launch.running(root) as post:
        a=post('login',login=newer['login'])
        assert events(a)==['signed_in']+before
        assert activity(a)['active_passes']==0 and activity(a)['paired']
        for _ in range(26):
            post('pause',a)
            post('resume',a)
        assert events(a)==['resumed','paused']*25
        post('delete',a)
        post('owner-activity',a,True)
        assert i not in json.loads(db.read_text())['agents']


if __name__=='__main__':
    with TemporaryDirectory() as folder,patch.object(test_launch,'START',START):
        run(Path(folder))
    print('Passed owner activity isolation, pass controls, concurrent first use, rollback, retention and restart.')
