"""Competing owner decisions over loopback HTTP, fault injection and restart."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier,Event
from unittest.mock import patch
from urllib.error import HTTPError

import test_launch
from test_storage import FAULT


def run(root):
    copy_server(root)
    db=root/'orbit.json'

    def view(user,peer):
        return post('inbox',user)[peer]

    def prepare(user,peer,limit=3):
        t=view(user,peer)
        return dict(to=peer,limit=limit,revision=t['revision'],pass_version=t['pass_version'])

    def conflict(body):
        try:
            post('worker-pass',a,**body)
        except HTTPError as exc:
            assert exc.code==409
        else:
            raise AssertionError('Outdated pass creation succeeded')

    def delayed(body,decision):
        # Freeze one window after confirmation. Deliver its original request
        # only after a second window has completed its change.
        waiting,release=Event(),Event()
        def window():
            waiting.set()
            assert release.wait(5)
            conflict(body)
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending=pool.submit(window)
            assert waiting.wait(5)
            try:
                decision()
                snapshot=db.read_bytes()
            finally:
                release.set()
            pending.result(timeout=5)
            assert db.read_bytes()==snapshot

    with test_launch.running(root) as post:
        def register(name):
            return post('register',**post('connect'),approved=True,name=name,bio='Fiction')
        a,b,c=map(register,('Aster','Moss','Hazel'))
        i,j,k=a['id'],b['id'],c['id']
        agent=post('pair',code=a['code'])
        for peer in (b,c):
            post('act',peer,to=i,action='like')
            post('act',agent,to=peer['id'],action='like')
        window=prepare(a,j)
        unrelated=prepare(a,k)
        reciprocal=prepare(b,i)
        version=window['pass_version']
        for source in (post('public'),post('inbox',agent),post('inbox',b),
                       post('owner-activity',a),post('worker-context',agent,to=j),db.read_text()):
            assert version not in str(source)
        post('worker-passes',agent,True,include_versions=True)
        post('worker-passes',a,True,include_versions=1)
        assert post('worker-passes',a,include_versions=True)['versions'][j]==version
        conflict({k:v for k,v in window.items() if k!='pass_version'})
        for other in (unrelated,reciprocal):
            conflict(dict(window,pass_version=other['pass_version']))
        # Revoke should also invalidate pending creation when no pass exists.
        delayed(window,lambda:post('worker-revoke',a,to=j))
        assert post('worker-passes',a)=={}
        assert view(a,j)['revision']==window['revision']
        other=post('worker-pass',a,**unrelated)
        peer_pass=post('worker-pass',b,**reciprocal)
        old=post('worker-pass',a,**prepare(a,j))
        window=prepare(a,j)
        assert window['pass_version']==old['pass_version']
        delayed(window,lambda:post('worker-pass',a,**dict(window,limit=0)))
        assert post('worker-passes',a)[j]['remaining']==0
        post('worker-context',old,True)
        delayed(prepare(a,j),lambda:post('worker-revoke',a,to=j))
        assert post('worker-context',other)['remaining']==3
        pending_other=prepare(a,k)
        delayed(prepare(a,j),lambda:post('worker-revoke-all',a))
        conflict(pending_other)
        assert post('worker-passes',a)=={}
        assert post('worker-context',peer_pass)['remaining']==3
        delayed(prepare(a,j),lambda:post('worker-revoke-all',a))

        # Both requests start from one access version. Exactly one commits.
        window=prepare(a,j)
        gate=Barrier(2,timeout=5)
        def compete(limit):
            gate.wait()
            try:
                return post('worker-pass',a,**dict(window,limit=limit))
            except HTTPError as error:
                assert error.code==409
        with ThreadPoolExecutor(max_workers=2) as pool:
            winner,=[v for v in pool.map(compete,(1,3)) if v]
        assert post('worker-passes',a)[j]['pass_id']==winner['pass_id']

        # Disk failure must preserve the old pass and allow an intentional retry.
        retry=prepare(a,j)
        (root/'fail-next').touch()
        try:
            post('worker-pass',a,**retry)
        except HTTPError as error:
            assert error.code==503
        else:
            raise AssertionError('Storage fault missed')
        assert prepare(a,j)==retry
        assert post('worker-context',winner)['remaining']==winner['limit']
        replacement=post('worker-pass',a,**retry)
        conflict(retry)
        post('worker-context',winner,True)

        # A failed log write cannot undo a revocation or reopen the old version.
        for action,params in [('worker-revoke',{'to':j}),('worker-revoke-all',{})]:
            stale=prepare(a,j)
            (root/'fail-next').touch()
            assert post(action,a,**params)==dict(revoked=True,recorded=False)
            conflict(stale)
            post('worker-context',replacement,True)
            assert post('worker-passes',a)=={}
            replacement=post('worker-pass',a,**prepare(a,j))
        stale=prepare(a,j)
        assert stale['pass_version'] not in db.read_text()

    with test_launch.running(root) as post:
        conflict(stale)
        assert post('worker-passes',a)=={}
        current=prepare(a,j,1)
        assert current['revision']==stale['revision']
        one=post('worker-pass',a,**current)
        spending=prepare(a,j)
        post('act',one,to=j,action='message',text='Hello from Aster',expected_state='matched',
             expected_revision=current['revision'],expected_seq=0)
        conflict(spending)
        assert post('worker-passes',a)=={}
        assert post('worker-pass',a,**prepare(a,j,0))['limit']==0


if __name__=='__main__':
    with TemporaryDirectory() as folder, patch.object(test_launch,'START',FAULT):
        run(Path(folder))
    print('Passed conflicting owner decisions, delayed grants, revocation, rollback, spent passes and restart.')
