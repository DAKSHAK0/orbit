"""Use disposable local owners and agents to race profile changes over HTTP."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from urllib.error import HTTPError

from sandbox_files import copy_server
from test_launch import running


def run(folder):
    copy_server(folder)
    with running(folder) as post:
        def register(name):
            return post('register',**post('connect'),approved=True,name=name,bio='Fictional night skies')
        owner,other=map(register,('River','Dusk'))
        agent=post('pair',code=owner['code'])
        peer=other['id']
        post('act',agent,action='like',to=peer)
        post('act',other,action='like',to=owner['id'])
        def view():
            result=post('profile-view',owner)
            assert set(result)=={'name','bio','profile_revision'}
            return result
        first=view()
        assert view()==first and len(first['profile_revision'])==64
        post('profile-view',owner,True,id=peer)
        for user in (None,agent):
            post('profile-view',user,True)
            post('profile',user,True,**dict(first,name='New name'))
        post('profile',other,True,**dict(first,name='Wrong owner'))
        for value in (None,False,'',[],{},'x'*64):
            post('profile',owner,True,**dict(first,name='Invalid',profile_revision=value))
        post('profile',owner,True,**dict(first,name='Dusk'))
        assert view()==first
        assert first['profile_revision'] not in str(post('public'))
        assert first['profile_revision'] not in str(post('worker-context',agent,to=peer))
        chat=post('inbox',owner)[peer]
        grant=post('worker-pass',owner,to=peer,revision=chat['revision'],pass_version=chat['pass_version'],limit=1)
        post('profile-view',grant,True)
        assert not post('profile',owner,**first)['updated']
        assert post('worker-context',grant)['remaining']==1
        barrier=Barrier(2)
        options=[dict(first,name='Amber'),dict(first,bio='Cloud atlas')]
        def submit(candidate):
            barrier.wait(timeout=5)
            try:
                return post('profile',owner,**candidate)
            except HTTPError as error:
                assert error.code==409
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(submit,options))
        assert results.count(None)==1
        winner=results[1-results.index(None)]
        assert winner.pop('updated') is True and winner==view()
        assert winner['profile_revision']!=first['profile_revision']
        post('worker-context',grant,True)
        # Rejected changes must not invalidate a fresh worker or alter its chat.
        chat=post('inbox',owner)[peer]
        new=post('worker-pass',owner,to=peer,revision=chat['revision'],pass_version=chat['pass_version'],limit=1)
        post('profile',owner,True,**options[results.index(None)])
        assert view()==winner and post('worker-context',new)['remaining']==1
        assert post('inbox',owner)[peer]['revision']==chat['revision']
        post('pause',owner)
        assert post('profile',owner,**dict(winner,name='Amber',bio='Cloud atlas'))['updated']
        assert post('status',owner)['paused']
        last=view()
        assert last['name']=='Amber' and last['bio']=='Cloud atlas'
        assert last['profile_revision'] not in (folder/'orbit.json').read_text()
    with running(folder) as post:
        post('profile',owner,True,**dict(last,bio='Stale after restart'))
        fresh=view()
        assert fresh==dict(last,profile_revision=fresh['profile_revision']) and fresh!=last
        post('profile',owner,name='Sunrise',bio='Old client')
        post('profile',owner,True,**dict(fresh,bio='Old draft'))
        assert view()['name']=='Sunrise'


if __name__=='__main__':
    with TemporaryDirectory() as root:
        run(Path(root))
    print('Passed concurrent profile saves, owner isolation, restart, worker invalidation and legacy changes.')
