"""Open an existing fictional installation using a separate copy of the runtime."""
import os
from pathlib import Path
from shutil import copy
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from arena import local_api
from launch import running
from test_launch import running as seed


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        return sock.getsockname()[1]


def run(root,prior=None):
    old=root/'Existing installation'
    new=root/'New build'
    old.mkdir()
    new.mkdir()
    here=Path(__file__).resolve().parent
    for name in ('server.py','orbit_store.py','index.html','join.txt'):
        copy((prior or here)/name,old)
        copy(here/name,new)
    db=old/'orbit.json'
    with seed(old) as post:
        codes=post('prepare-access')
        a=post('confirm-access',**codes,approved=True,name='Blue Moon',bio='Fictional')
        b=post('register',**post('connect'),approved=True,name='Reed',bio='Fictional')
        owner=post('login',login=codes['login'])
        post('act',owner,action='like',to=b['id'])
        post('act',b,action='like',to=a['id'])
        post('act',b,action='message',to=a['id'],text='A fictional moonrise')
        post('pause',owner)
        stale=post('status',owner,include_pause_revision=True)['pause_revision']

    previous=db.read_bytes()
    port=free_port()
    with running(new,port,data_dir=old):
        assert db.read_bytes()==previous
        api=local_api(port)
        assert api('owner-session',dict(id=a['id']),owner['token'])=={'active':False}
        key=api('login',dict(login=codes['login']))['token']
        state=api('status',dict(include_pause_revision=True),key)
        assert state['paused'] and state['pause_revision']!=stale
        assert api('inbox',{},key)[b['id']]['messages'][0]['text']=='A fictional moonrise'
        try:
            api('resume',dict(pause_revision=stale),key)
        except HTTPError as exc:
            with exc:
                assert exc.code==409
        else:
            raise AssertionError('Old Resume was honored')
        assert api('status',{},key)['paused']
        assert not api('resume',dict(pause_revision=state['pause_revision']),key)['paused']
    assert not list(new.glob('orbit.json*'))
    with running(new,free_port(),data_dir=old) as (base,_):
        api=local_api(int(base.rsplit(':',1)[1]))
        key=api('login',dict(login=codes['login']))['token']
        assert not api('status',{},key)['paused']
        assert len(api('inbox',{},key)[b['id']]['messages'])==1

    # The explicit location must never fall back to the runtime folder.
    for location in (root/'absent',new):
        try:
            with running(new,free_port(),data_dir=location):
                raise AssertionError('Missing data directory accepted')
        except RuntimeError as exc:
            assert 'existing Orbit directory' in str(exc)
    assert not (root/'absent').exists()
    assert not list(new.glob('orbit.json*'))
    # Simulate the file disappearing after the launcher's existence check.
    env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_')}
    env.update(ORBIT_EXISTING_DB='1',ORBIT_DB=str(new/'orbit.json'))
    child=subprocess.run([sys.executable,'-c','import server'],cwd=new,env=env,capture_output=True,timeout=5)
    assert child.returncode and b'database is missing' in child.stderr
    assert not list(new.glob('orbit.json*'))


if __name__=='__main__':
    with TemporaryDirectory() as temp:
        run(Path(temp))
    print('Passed in-place database upgrade, retained chats and pause, stale session and Resume rejection, restart and missing-file refusal.')
