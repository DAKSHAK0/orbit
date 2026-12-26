"""Exercise saved-code confirmation with fictional owners on disposable loopback servers."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from urllib.error import HTTPError

from sandbox_files import copy_server
from test_enrollment import START
import test_launch


def run(root):
    copy_server(root)
    clock=root/'clock'
    clock.write_text('0')
    db=root/'orbit.json'
    with test_launch.running(root) as post:
        def join(name):
            return post('register',**post('connect'),name=name,bio='Fiction',approved=True)
        owner,peer=map(join,('Nimbus','Halo'))
        agent=post('pair',code=owner['code'])
        post('act',agent,to=peer['id'],action='like')
        post('act',peer,to=owner['id'],action='like')
        chat=post('inbox',owner)[peer['id']]
        grant=post('worker-pass',owner,to=peer['id'],revision=chat['revision'],
                   pass_version=chat['pass_version'],limit=1)

        def prepare(replace=True):
            before=db.read_bytes()
            result=post('prepare-recovery',owner,replace=replace)
            assert set(result)=={'code','expires_in'} and result['expires_in']==900
            assert db.read_bytes()==before
            return result['code']

        def revision():
            return post('status',owner)['recovery_revision']

        def activate(code,reject=False):
            return post('confirm-recovery',owner,reject,code=code,approved=True)

        first=prepare(False)
        post('prepare-access',None,True,code=first)
        for user in (None,agent,grant):
            post('prepare-recovery',user,True,replace=False)
        for user in (None,agent,peer,grant):
            post('confirm-recovery',user,True,code=first,approved=True)
            post('discard-recovery',user,True,code=first)
        for approval in (1,False,'yes',None):
            post('confirm-recovery',owner,True,code=first,approved=approval)
        assert not post('status',owner)['recovery_enabled']
        assert activate(first)==dict(active=True,already_active=False,recovery_revision=revision())
        post('recovery-code',owner,True)
        post('prepare-recovery',owner,True,replace=False)
        # Simulate losing the prepare response. No owner state has changed.
        prepare()
        post('prepare-access',code=first)
        draft=prepare()
        assert post('discard-recovery',owner,code=draft)==dict(active=False,recovery_enabled=True)
        activate(draft,True)
        expired=prepare()
        clock.write_text('900')
        activate(expired,True)
        assert post('worker-context',agent,to=peer['id'])['revision']==chat['revision']
        post('prepare-access',code=first)
        delayed=prepare()
        post('sign-out-timer',owner,code=first,seconds=900)
        activate(delayed,True)
        post('sign-out-timer',owner,code=first,seconds=0)
        activate(delayed,True)
        retry=prepare()
        before=db.read_bytes()
        (root/'fail-next').touch()
        try:
            activate(retry)
        except HTTPError as error:
            assert error.code==503
        else:
            raise AssertionError('Expected failed save')
        assert db.read_bytes()==before
        post('prepare-access',code=first)
        post('prepare-access',None,True,code=retry)
        activate(retry)  # Ignore the successful response, then retry.
        after=db.read_bytes()
        assert activate(retry)==dict(active=True,already_active=True,recovery_revision=revision())
        assert post('discard-recovery',owner,code=retry)['active']
        assert db.read_bytes()==after
        post('prepare-access',None,True,code=first)
        post('prepare-access',code=retry)
        choices=[prepare(),prepare()]
        barrier=Barrier(2)
        def race(candidate):
            barrier.wait(timeout=5)
            return activate(candidate,'either')
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(race,choices))
        assert results.count(None)==1
        rejected=choices[results.index(None)]
        active=choices[1-results.index(None)]
        activate(rejected,True)
        post('prepare-access',None,True,code=rejected)
        post('prepare-access',code=active)
        assert post('inbox',agent)[peer['id']]['revision']==chat['revision']
        assert not post('status',owner)['paused']
        activity=post('owner-activity',owner)
        events=[entry['event'] for entry in activity['events']]
        assert events.count('recovery_enabled')==1 and events.count('recovery_replaced')==2
        abandoned=prepare()
        for secret in [first,draft,retry,expired,abandoned,*choices]:
            assert secret not in str(activity) and secret.encode() not in db.read_bytes()
            assert secret not in str(post('public'))

    with test_launch.running(root) as post:
        assert activate(active)==dict(active=True,already_active=True,recovery_revision=revision())
        activate(abandoned,True)
        post('prepare-access',code=active)
        post('cancel-recovery',owner,recovery_revision=revision())
        activate(active,True)
        # A competing first-code draft must never revive after enable/disable.
        left,right=prepare(False),prepare(False)
        activate(left)
        post('cancel-recovery',owner,recovery_revision=revision())
        activate(right,True)
        assert not post('status',owner)['recovery_enabled']


if __name__=='__main__':
    with TemporaryDirectory() as folder,patch.object(test_launch,'START',START):
        run(Path(folder))
    print('Passed recovery draft isolation, confirmation, cancellation, expiry, rollback, retries, races and restart.')
