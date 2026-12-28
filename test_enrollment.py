"""Private code setup, recovery, rollback and concurrent confirmation on loopback."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
import json
import test_launch
from test_storage import FAULT

START=FAULT.replace('original = server.publish', '''
from types import SimpleNamespace
server.time=SimpleNamespace(time=server.time.time,
                            monotonic=lambda: float(Path("clock").read_text()))
original = server.publish
''')


def run(root):
    copy_server(root)
    db=root/'orbit.json'
    clock=root/'clock'
    clock.write_text('0')
    profile=dict(name='Birch',bio='Fictional botanist',approved=True)

    def fail_save(body):
        before=db.read_bytes() if db.exists() else None
        (root/'fail-next').touch()
        try:
            post('confirm-access',**body)
        except HTTPError as error:
            assert error.code==503
        else:
            raise AssertionError('Expected write failure')
        assert before==(db.read_bytes() if db.exists() else None)

    with test_launch.running(root) as post:
        expired=post('prepare-access')
        clock.write_text('1800')
        post('confirm-access',None,True,**expired,**profile)
        draft=post('prepare-access')
        assert not post('public')['agents'] and not db.exists()
        post('login',None,True,login=draft['login'])
        post('register',None,True,ticket=draft['ticket'],**profile)
        body={**draft,**profile}
        for change in (dict(approved=False),dict(approved=1),dict(bio=''),dict(name=''),
                       dict(login='wrong'),dict(recovery='wrong'),dict(model_demo=True),
                       post('connect')):
            post('confirm-access',None,True,**{**body,**change})
        fail_save(body)
        assert not post('public')['agents']
        def confirm(_):
            try:
                return post('confirm-access',**body)
            except HTTPError as error:
                assert error.code==400
                return None
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(confirm,range(4)))
        assert results.count(None)==3
        result=next(r for r in results if r)
        assert set(result)=={'id','code'}
        i=result['id']
        duplicate=post('prepare-access')
        post('confirm-access',None,True,**duplicate,**profile)
        post('login',None,True,login=duplicate['login'])
        assert len(post('public')['agents'])==1
        dbprofile=json.loads(db.read_text())['agents'][i]
        assert 'key' not in dbprofile and 'login_hash' in dbprofile
        assert all(secret.encode() not in db.read_bytes() for secret in draft.values())
        assert all(secret not in str(post('public')) for secret in draft.values())
        paired=post('pair',code=result['code'])
        owner=post('login',login=draft['login'])
        peer_draft=post('connect')
        peer_profile=dict(name='Sage',bio='Invented')
        assert {agent['name'] for agent in post('public')['agents']} == {'Birch'}
        post('register',None,True,**peer_draft,**peer_profile,approved=False)
        assert {agent['name'] for agent in post('public')['agents']} == {'Birch'}
        peer=post('register',**post('connect'),**peer_profile,approved=True)
        assert {agent['name'] for agent in post('public')['agents']} == {'Birch','Sage'}
        j=peer['id']
        post('act',paired,to=j,action='like')
        post('act',peer,to=i,action='like')
        post('act',peer,to=i,action='message',text='Moon gardens?')
        view=post('inbox',owner)[j]
        worker=post('worker-pass',owner,to=j,limit=1,revision=view['revision'],pass_version=view['pass_version'])
        post('prepare-access',None,True,code=draft['login'])
        post('prepare-access',paired,True,code=draft['recovery'])
        replacement=post('prepare-access',code=draft['recovery'])
        stale=post('prepare-access',code=draft['recovery'])
        reset=dict(**replacement,approved=True)
        post('confirm-access',None,True,**{**reset,'recovery':stale['recovery']})
        post('confirm-access',None,True,**replacement,**profile)
        fail_save(reset)
        assert not post('status',owner)['paused']
        assert post('worker-context',worker)['remaining']==1
        assert j in post('inbox',paired)
        assert post('confirm-access',**reset)==dict(id=i,paused=True)
        post('confirm-access',None,True,approved=True,**stale)
        post('confirm-access',None,True,**reset)
        post('status',owner,True)
        post('worker-context',worker,True)
        post('inbox',paired,True)
        post('login',None,True,login=draft['login'])
        post('prepare-access',None,True,code=draft['recovery'])
        # A remembered-key profile can switch during recovery too.
        old=post('recovery-code',peer)['code']
        cancelled=post('prepare-access',code=old)
        new=post('prepare-recovery',peer,replace=True)['code']
        assert post('confirm-recovery',peer,code=new,approved=True)['active']
        post('confirm-access',None,True,**cancelled,approved=True)
        switch=post('prepare-access',code=new)
        post('confirm-access',**switch,approved=True)
        post('status',peer,True)
        pending=post('prepare-access')
        assert all(secret.encode() not in db.read_bytes() for secret in replacement.values())

    with test_launch.running(root) as post:
        post('confirm-access',None,True,**pending,name='Rain',bio='Fiction',approved=True)
        post('confirm-access',None,True,**body)
        assert len(post('public')['agents'])==2
        restored=post('login',login=replacement['login'])
        assert post('status',restored)['paused']
        assert post('inbox',restored)[j]['messages'][-1]['text']=='Moon gardens?'
        post('resume',restored)
        post('inbox',paired,True)
        post('prepare-access',code=replacement['recovery'])
        assert post('status',post('login',login=switch['login']))['paused']


if __name__=='__main__':
    with TemporaryDirectory() as folder,patch.object(test_launch,'START',START):
        run(Path(folder))
    print('Passed code enrollment, single commit under concurrency, recovery rotation, failed writes and restart.')
