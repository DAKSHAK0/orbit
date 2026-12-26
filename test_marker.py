"""Exercise missing-file startup protection with disposable fictional databases."""
import os
from pathlib import Path
from shutil import copy
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

import backup
import launch
from orbit_store import MISSING_DB_EXIT, MISSING_DB_MESSAGE
from sandbox_files import copy_server
import test_launch


ENV={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_') and k!='EMPTY'}


def child(root,script='import server',**options):
    return subprocess.run([sys.executable,'-c',script],cwd=root,env=dict(ENV,**options),
                          text=True,capture_output=True,timeout=6)


def setup(root):
    root.mkdir()
    copy_server(root)
    for name in ('index.html','join.txt'):
        copy(Path(__file__).with_name(name),root)
    return root/'orbit.json',root/'orbit.json.initialized'


def missing(root,**options):
    result=child(root,**options)
    assert result.returncode==MISSING_DB_EXIT and not result.stdout
    assert result.stderr.strip()==MISSING_DB_MESSAGE
    assert not (root/options.get('ORBIT_DB','orbit.json')).exists()


def test_restart(root,port):
    db,marker=setup(root)
    with patch.dict(os.environ,{'EMPTY':'1'}),launch.running(root,port):
        assert not db.exists() and not marker.exists()
    # An empty lock file from an earlier run does not establish a database.
    assert (root/'orbit.json.lock').exists()
    with test_launch.running(root) as post:
        assert post('public')['agents']==[]
        ticket=post('connect')
        assert not marker.exists()
        owner=post('register',**ticket,approved=True,name='Comet',bio='Fictional astronomer')
        assert marker.read_bytes()==b''
        post('pause',owner)
    raw=db.read_bytes()
    snap=root/'saved.json'
    backup.create(db,snap)
    moved=root/'moved.json'
    db.rename(moved)
    missing(root)
    missing(root,EMPTY='1')
    with patch.dict(os.environ,{'EMPTY':''}):
        try:
            with launch.running(root,port):
                raise AssertionError('Missing database reached browser launch')
        except RuntimeError as error:
            assert str(error)==MISSING_DB_MESSAGE
    assert not db.exists() and moved.read_bytes()==raw and marker.read_bytes()==b''
    # A separate restore is usable even while the original path is blocked.
    recovered=root/'recovered'
    backup.restore(snap,recovered)
    with launch.running(root,port,restored=recovered):
        assert (recovered/marker.name).read_bytes()==b''
        profile=next(iter(backup.read(recovered/db.name)['agents'].values()))
        assert profile['name']=='Comet' and profile['paused']
        assert 'key' not in profile and 'recovery_hash' in profile
    missing(root)
    moved.rename(db)
    with test_launch.running(root) as post:
        assert post('status',owner)['paused']
        assert not post('resume',owner)['paused']
    with test_launch.running(root) as post:
        assert not post('status',owner)['paused']
        post('delete',owner)
    # A zero-profile database is still established.
    assert not backup.read(db)['agents']
    db.unlink()
    missing(root)


def test_upgrade(root,port):
    db,marker=setup(root)
    db.write_bytes(b'{"agents":{},"pairs":{},"events":[],"turn":4}')
    original=db.read_bytes()
    with launch.running(root,port):
        assert marker.read_bytes()==b'' and db.read_bytes()==original
    db.unlink()
    missing(root)
    # Markers are scoped to the chosen path, including custom filenames.
    with patch.dict(os.environ,{'EMPTY':''}):
        seeded=root/'seeded'
        demo,demo_marker=setup(seeded)
        with launch.running(seeded,port):
            assert len(backup.read(demo)['agents'])==8 and demo_marker.read_bytes()==b''
        demo.unlink()
        missing(seeded)
    assert child(root,ORBIT_DB='other.json').returncode==0
    assert not (root/'other.json.initialized').exists()
    assert child(root,'import server; server.save()',ORBIT_DB='other.json').returncode==0
    (root/'other.json').unlink()
    missing(root,ORBIT_DB='other.json')
    bad=root/'damaged.json'
    bad.write_bytes(b'{}')
    assert child(root,ORBIT_DB=bad.name).returncode!=0
    assert not (root/'damaged.json.initialized').exists()


def test_faults(root):
    db,marker=setup(root)
    for fault in ('marker','publication'):
        # Simulate a failed marker flush and a failed first publication.
        result=child(root,FAULT,FAULT=fault)
        assert result.returncode==0,result.stderr
        assert not db.exists() and not marker.exists() and not list(root.glob('tmp*'))
        assert child(root).returncode==0
    result=child(root,FAULT,FAULT='interrupted')
    assert result.returncode==17 and marker.read_bytes()==b'' and not db.exists()
    missing(root)
    # Invalid marker contents never enter a user-facing diagnostic.
    marker.write_bytes(b'Private fictional text')
    result=child(root)
    assert result.returncode!=0 and 'Private' not in result.stderr and 'Traceback' not in result.stderr
    assert marker.read_bytes()==b'Private fictional text' and not db.exists()
    if os.name=='posix':
        marker.rename(root/'private')
        marker.symlink_to(root/'private')
        assert child(root).returncode!=0 and (root/'private').read_bytes()==b'Private fictional text'


FAULT="""
import os,server
mode=os.environ['FAULT']
if mode=='marker':
    flush=os.fsync
    def fail(fd):
        if server.marker_path.exists():
            raise OSError('simulated marker failure')
        flush(fd)
    os.fsync=fail
else:
    def fail(tmp):
        assert server.marker_path.exists()
        if mode=='interrupted':
            os._exit(17)
        raise OSError('simulated first save failure')
    server.publish=fail
ticket=server.transact('/connect',{},'')
try:
    server.transact('/register',dict(**ticket,name='Quill',bio='Fiction',approved=True),'')
except OSError:
    assert not server.agents and server.digest(ticket['ticket']) in server.tickets
    assert server.marker_id is None and server.database_id is None
    server.check_storage()
else:
    raise AssertionError('Unexpected save')
"""


def test_live(root):
    db,marker=setup(root)
    with test_launch.running(root) as post:
        owner=post('register',**post('connect'),approved=True,name='Sage',bio='Fiction')
        before=db.read_bytes()
        marker.rename(root/'previous')
        marker.touch()
        try:
            post('pause',owner)
        except HTTPError as exc:
            assert exc.code==503
        else:
            raise AssertionError('Replaced marker went undetected')
        assert db.read_bytes()==before


if __name__=='__main__':
    with TemporaryDirectory() as folder:
        root=Path(folder)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        test_restart(root/'live',port)
        test_upgrade(root/'upgrade',port)
        test_faults(root/'faults')
        test_live(root/'conflict')
    print('Passed missing database refusal, empty startup, first-save failures, interruption, upgrades, restored access and marker conflicts.')
