"""Only disable the saved recovery code the owner reviewed, on isolated loopback."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from urllib.error import HTTPError

from sandbox_files import copy_server
from test_storage import FAULT
import test_launch


def run(root):
    copy_server(root)
    db=root/'orbit.json'
    def register(name):
        return post('register',**post('connect'),name=name,bio='Fictional aurora',approved=True)
    def view():
        return post('status',owner)['recovery_revision']
    def rejected(revision,expected=409):
        before=db.read_bytes()
        try:
            post('cancel-recovery',owner,recovery_revision=revision)
        except HTTPError as error:
            assert error.code==expected
        else:
            raise AssertionError('Unexpected recovery change')
        assert db.read_bytes()==before
    def prepare(revision):
        return post('prepare-recovery',owner,replace=True,recovery_revision=revision)['code']
    def events():
        return [e['event'] for e in post('owner-activity',owner)['events']]

    with test_launch.running(root) as post:
        owner,other=register('Nettle'),register('Lilac')
        agent=post('pair',code=owner['code'])
        assert 'recovery_revision' not in post('status',owner)
        post('recovery-code',owner)
        post('recovery-code',other)
        stale=view()
        assert len(stale)==64 and stale==view()
        for actor in (None,agent,other):
            post('cancel-recovery',actor,True,recovery_revision=stale)
        for body in ({},{'recovery_revision':stale,'extra':True}):
            post('cancel-recovery',owner,True,**body)
        for value in ('',None,True,1,[],{},'X'*64,'0'*63):
            rejected(value,400)
        rejected(post('status',other)['recovery_revision'])
        code=prepare(stale)
        saved=post('confirm-recovery',owner,code=code,approved=True)
        current=view()
        assert current!=stale and current==saved['recovery_revision']
        pending=prepare(current)
        rejected(stale)
        post('prepare-recovery',owner,True,replace=True,recovery_revision=stale)
        post('prepare-access',code=code)
        assert 'recovery_disabled' not in events()
        for data in (post('public'),post('owner-activity',owner),db.read_bytes()):
            assert all(value not in str(data) for value in (current,stale,code,pending))
        post('sign-out-timer',owner,code=code,seconds=900)
        rejected(current,400)
        post('sign-out-timer',owner,code=code,seconds=0)
        post('pause',owner)
        pending=prepare(current)
        (root/'fail-next').touch()
        rejected(current,503)
        assert current==view() and 'recovery_disabled' not in events()
        post('prepare-access',code=code)
        assert post('confirm-recovery',owner,code=pending,approved=True)['active']
        prior=view()
    with test_launch.running(root) as post:
        rejected(prior)
        post('prepare-access',code=pending)
        fresh=view()
        assert fresh!=prior
        (root/'fail-next').touch()
        rejected(fresh,503)
        assert view()==fresh
        # Simulate a lost response after commit, followed by a delayed duplicate.
        post('cancel-recovery',owner,recovery_revision=fresh)
        assert not post('status',owner)['recovery_enabled']
        rejected(fresh)
        post('prepare-access',None,True,code=pending)
        active=post('recovery-code',owner)['code']
        rejected(fresh)
        post('prepare-access',code=active)
        assert events().count('recovery_disabled')==1
        assert post('status',owner)['paused']
        # A pending replacement and disable cannot both commit.
        revision=view()
        replacement=prepare(revision)
        barrier=Barrier(2)
        def submit(disable):
            barrier.wait(timeout=5)
            if disable:
                return post('cancel-recovery',owner,'either',recovery_revision=revision)
            return post('confirm-recovery',owner,'either',code=replacement,approved=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            disabled,rotated=pool.map(submit,(True,False))
        assert bool(disabled)!=bool(rotated)
        assert post('status',owner)['recovery_enabled']==bool(rotated)
        post('prepare-access',None,True,code=active)
        post('prepare-access',None,bool(disabled),code=replacement)
        assert events().count('recovery_disabled')==1+int(bool(disabled))


if __name__=='__main__':
    with TemporaryDirectory() as folder,patch.object(test_launch,'START',FAULT):
        run(Path(folder))
    print('Passed versioned recovery disable, stale tabs, timer, rollback, lost replies, restart and concurrent activation.')
