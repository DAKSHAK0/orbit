"""Server-enforced owner timers on a simulated clock, using isolated loopback HTTP."""
from sandbox_files import copy_server
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
import test_launch
from test_recovery import new_owner
from test_storage import FAULT

START = FAULT.replace('original = server.publish', """
server.wall_time = lambda: float(Path('now').read_text())
original = server.publish
""")


def run(root):
    copy_server(root)
    clock = root / 'now'
    db = root / 'orbit.json'
    clock.write_text('1000')

    def fail_write(post, path, owner, **kwargs):
        before = db.read_bytes()
        (root / 'fail-next').touch()
        try:
            post(path, owner, **kwargs)
        except HTTPError as exc:
            assert exc.code == 503
        else:
            raise AssertionError('Expected storage failure')
        assert db.read_bytes() == before

    with test_launch.running(root) as post:
        def register(name):
            return post('register', **post('connect'), name=name, bio='Fiction', approved=True)
        a, b, c = map(register, ('Maris', 'Flor', 'Pico'))
        i, j = a['id'], b['id']
        agent = post('pair', code=a['code'])
        code = post('recovery-code', a)['code']
        other = post('recovery-code', b)['code']
        for user, proof in ((None, code), (agent, code), (a, other), (c, code), (a, 'wrong')):
            post('sign-out-timer', user, True, code=proof, seconds=900)
        for bad in (None, False, True, '900', 900.0, -1, 1, 90000):
            post('sign-out-timer', a, True, code=code, seconds=bad)
        fail_write(post, 'sign-out-timer', a, code=code, seconds=900)
        assert 'expires_at' not in post('status', a)
        assert post('sign-out-timer', a, code=code, seconds=28800)['expires_at'] == 29800
        assert post('sign-out-timer', a, code=code, seconds=3600)['expires_at'] == 4600
        for path in ('recovery-code', 'cancel-recovery'):
            post(path, a, True)
        post('sign-out-timer', a, True, code=other, seconds=0)
        assert post('sign-out-timer', a, code=code, seconds=0)['expires_at'] is None
        code=post('prepare-recovery',a,replace=True)['code']
        assert post('confirm-recovery',a,code=code,approved=True)['active']
        post('sign-out-timer', a, code=code, seconds=900)
        assert 'expires_at' not in str(post('public'))
        assert post('owner-session', agent, id=i) == {'active': False}
        assert post('owner-session', b, id=i) == {'active': False}
        assert post('owner-session', a, id=i) == {'active': True, 'expires_at': 1900}
        assert post('pause', a)['expires_at'] == post('resume', a)['expires_at'] == 1900
        post('act', agent, action='like', to=j)
        post('act', b, action='like', to=i)
        post('act', b, action='message', text='A comet tonight?', to=i)

    with test_launch.running(root) as post:
        clock.write_text('1899.99')
        assert post('status', a)['expires_at'] == 1900
        view = post('inbox', a)[j]
        worker = post('worker-pass', a, to=j, revision=view['revision'], pass_version=view['pass_version'], limit=1)
        assert post('worker-context', worker)['remaining'] == 1
        pending = post('reissue', b)['code']
        post('sign-out-timer', b, code=other, seconds=900)
        clock.write_text('1900')
        fail_write(post, 'inbox', a)
        post('worker-context', worker, True)
        post('inbox', agent, True)
        post('status', a, True)
        assert post('owner-session', a, id=i) == {'active': False}
        post('act', b, True, action='message', text='Still there?', to=i)
        restored = new_owner(i)
        post('recover', code=code, new_key=restored['token'])
        assert post('status', restored) == dict(paused=True, recovery_enabled=False)
        assert post('inbox', restored)[j]['messages'][-1]['text'] == 'A comet tonight?'
        post('resume', restored)
        post('inbox', agent, True)
        post('worker-context', worker, True)
        post('recover', None, True, code=code, new_key=new_owner(i)['token'])
        # Recovery and manual sign-out both cancel an outstanding timer.
        backup = post('recovery-code', restored)['code']
        post('sign-out-timer', restored, code=backup, seconds=3600)
        replacement = new_owner(i)
        post('recover', code=backup, new_key=replacement['token'])
        assert 'expires_at' not in post('status', replacement)
        backup = post('recovery-code', replacement)['code']
        post('sign-out-timer', replacement, code=backup, seconds=900)
        post('sign-out', replacement, code=backup)
        clock.write_text('2800')
        post('pair', None, True, code=pending)
        second = new_owner(j)
        post('recover', code=other, new_key=second['token'])
        post('resume', second)
        post('pair', None, True, code=pending)
        assert not post('status', c)['paused']
        last = post('recovery-code', second)['code']
        post('sign-out-timer', second, code=last, seconds=900)

    clock.write_text('3700')
    with test_launch.running(root) as post:
        post('status', second, True)
        post('recover', None, True, code=last, new_key=second['token'])
        fresh = new_owner(j)
        post('recover', code=last, new_key=fresh['token'])
        assert post('status', fresh)['paused']
        assert post('sign-out', replacement, code=backup)['signed_out']
        assert not post('status', c)['paused']
        assert all(secret.encode() not in db.read_bytes() for secret in (last, backup, fresh['token']))


if __name__ == '__main__':
    with TemporaryDirectory() as folder, patch.object(test_launch, 'START', START):
        run(Path(folder))
    print('Passed owner timers, deadline enforcement, restart, storage faults, revocation and recovery.')
