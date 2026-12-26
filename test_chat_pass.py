"""Private pass inventory with multiple fictional chats and a controlled clock."""
from sandbox_files import copy_server
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
import test_launch
from test_storage import FAULT

# Only change Orbit's view of time in the isolated subprocess.
START=FAULT.replace('original = server.publish', """
class Clock:
    def __getattr__(self,name):
        import time
        return getattr(time,name)
    def monotonic(self):
        return float(Path('clock').read_text())
server.time=Clock()
original = server.publish
""")


def run(root):
    copy_server(root)
    db=root/'orbit.json'
    clock=root/'clock'
    clock.write_text('100')
    with test_launch.running(root) as post:
        def register(name):
            return post('register',**post('connect'),approved=True,name=name,bio='Fiction')
        access=post('prepare-access')
        first=post('confirm-access',**access,approved=True,name='Aster',bio='Sky maps')
        a=post('login',login=access['login'])
        agent=post('pair',code=first['code'])
        b,c=register('Fenn'),register('Sage')
        i,j,k=a['id'],b['id'],c['id']
        for peer in (b,c):
            post('act',peer,to=i,action='like')
            post('act',agent,to=peer['id'],action='like')

        def issue(user,target,limit):
            view=post('inbox',user)[target]
            return post('worker-pass',user,to=target,limit=limit,revision=view['revision'],pass_version=view['pass_version'])

        def check_passes():
            before=db.read_bytes()
            grants=post('worker-passes',a)
            inbox=post('inbox',a,after=9999)
            assert grants=={peer:v['reply_pass'] for peer,v in inbox.items() if 'reply_pass' in v}
            summary=post('owner-activity',a)
            assert summary['active_passes']==len(grants)
            assert summary['replies_left']==sum(g['remaining'] for g in grants.values())
            assert db.read_bytes()==before
            return grants

        assert check_passes()=={}
        preview=issue(a,k,0)
        three=issue(a,j,3)
        other=issue(b,i,1)
        expected={j:dict(pass_id=three['pass_id'],remaining=3,opened=False,expires_in=600),
                  k:dict(pass_id=preview['pass_id'],remaining=0,opened=False,expires_in=600)}
        assert check_passes()==expected
        for user in (None,agent,three,preview,other,dict(token=three['pass_id'])):
            post('worker-passes',user,True)
        post('worker-passes',a,True,to=j)
        assert set(post('worker-passes',b))=={i}
        assert post('worker-passes',c)=={}
        paired=post('inbox',agent)
        assert all('reply_pass' not in v for v in paired.values())
        assert 'reply_pass' not in post('inbox',c)[i]
        assert post('inbox',b)[i]['reply_pass']['pass_id']==other['pass_id']
        for grant in (three,preview,other):
            private=json.dumps([post('worker-passes',a),post('inbox',a),post('inbox',b)])
            assert grant['token'] not in private
            assert sha256(grant['token'].encode()).hexdigest() not in private
            assert grant['pass_id'] not in db.read_text()
        assert check_passes()==expected
        context=post('worker-context',three)
        for view in (paired,post('public'),post('inbox',b),context,
                     post('worker-context',agent,to=j),post('owner-activity',a)):
            assert three['pass_id'] not in str(view) and preview['pass_id'] not in str(view)
        assert 'opened' not in context and 'pass_id' not in context and 'expires_in' not in context
        expected[j]['opened']=True
        assert check_passes()==expected
        post('act',three,to=j,action='message',text='Fictional hello',expected_seq=0,
             expected_revision=context['revision'],expected_state=context['state'])
        expected[j]['remaining']=2
        assert check_passes()==expected

        (root/'fail-next').touch()
        try:
            issue(a,j,1)
        except HTTPError as error:
            assert error.code==503
        else:
            raise AssertionError('Expected failed replacement')
        assert check_passes()==expected
        clock.write_text('300')
        fresh=issue(a,j,1)
        assert fresh['pass_id']!=three['pass_id']
        post('worker-context',three,True)
        clock.write_text('699.9')
        assert check_passes()[k]['expires_in']==1
        expiring=post('inbox',a)[k]
        clock.write_text('700')
        try:
            post('worker-pass',a,to=k,limit=1,revision=expiring['revision'],
                 pass_version=expiring['pass_version'])
        except HTTPError as error:
            assert error.code==409
        else:
            raise AssertionError('An expired pass allowed its pending replacement')
        assert check_passes()=={j:dict(pass_id=fresh['pass_id'],remaining=1,opened=False,expires_in=200)}
        post('worker-context',preview,True)
        post('pause',b)
        assert check_passes()=={}
        post('resume',b)
        assert check_passes()=={}
        issue(a,j,0)
        issue(a,k,3)
        post('worker-revoke',a,to=j)
        assert set(check_passes())=={k}
        post('pause',a)
        post('resume',a)
        assert check_passes()=={}
        last=issue(a,j,3)
        post('lock',a)
        post('worker-passes',a,True)
        a=post('login',login=access['login'])
        assert check_passes()[j]['pass_id']==last['pass_id']
    with test_launch.running(root) as post:
        post('worker-passes',a,True)
        a=post('login',login=access['login'])
        assert check_passes()=={}
        post('worker-context',last,True)
        assert post('inbox',a)[j]['messages'][0]['text']=='Fictional hello'


if __name__=='__main__':
    with TemporaryDirectory() as folder, patch.object(test_launch,'START',START):
        run(Path(folder))
    print('Passed private per-chat pass status, expiry, replacement rollback, pause, session isolation and restart.')
