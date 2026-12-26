"""Real startup, offline checks and corruption tests using only disposable fictional records."""
from copy import deepcopy
import json
import os
from pathlib import Path
from shutil import copy
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

import backup
import launch
from orbit_store import decode_database
from sandbox_files import copy_server
from test_launch import running


def run(root):
    copy_server(root)
    for name in ('index.html','join.txt'):
        copy(Path(__file__).with_name(name),root)
    db=root/'orbit.json'
    env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_')}
    def child(*args):
        return subprocess.run([sys.executable,*args],cwd=root,env=env,capture_output=True,
                              text=True,timeout=5)
    assert child('orbit_store.py').returncode==1 and not db.exists()
    with running(root) as post:
        access=post('prepare-access')
        a=post('confirm-access',**access,approved=True,name='Piper',bio='Imaginary pilot')
        owner=post('login',login=access['login'])
        paired=post('pair',code=a['code'])
        def register(name):
            return post('register',**post('connect'),approved=True,name=name,bio='Fiction')
        b,c=register('Maple'),register('Rain')
        i,j,k=a['id'],b['id'],c['id']
        for peer in (b,c):
            post('act',paired,to=peer['id'],action='like')
            post('act',peer,to=i,action='like')
        post('act',paired,to=k,action='message',text='Second conversation')
        post('act',paired,to=j,action='message',text='Private lighthouse')
        post('act',b,to=i,action='message',text='A beam of light',reply_to=2)
        post('act',paired,to=j,action='invite')
        post('pause',c)
        post('sign-out-timer',owner,seconds=900,code=access['recovery'])
    raw=db.read_bytes()
    saved=decode_database(raw)
    assert child('orbit_store.py').returncode==0 and db.read_bytes()==raw
    key=':'.join(sorted((i,j)))
    secrets=['Private lighthouse','Piper',saved['agents'][i]['login_hash'],access['login']]
    duplicate=raw.replace(b'"paused": true',b'"paused": true,"paused": false')
    assert duplicate!=raw
    bad=[duplicate,raw[:-2],b'{}',b'\xff',b'["Piper"]',b'['*1200+b']'*1200]
    for change in (
        lambda d,a,t,m:a.update(paused=0),
        lambda d,a,t,m:a.update(paused=True),
        lambda d,a,t,m:a.update(name='MAPLE'),
        lambda d,a,t,m:a.update(key='a'*64),
        lambda d,a,t,m:a.pop('recovery_hash'),
        lambda d,a,t,m:a.update(login_hash='Piper'),
        lambda d,a,t,m:a.update(agent_key=d['agents'][j]['key']),
        lambda d,a,t,m:a.update(expires_at=float('nan')),
        lambda d,a,t,m:a['_access_log'][0].update(event='Piper'),
        lambda d,a,t,m:t.update(by=k),
        lambda d,a,t,m:t.update(revision='Piper'),
        lambda d,a,t,m:t.update(state='married'),
        lambda d,a,t,m:t['relationship_history'][0].update(by=j),
        lambda d,a,t,m:t['_reviews'][i].update(action='accept'),
        lambda d,a,t,m:m[0].update(sender=k),
        lambda d,a,t,m:m[0].update(seq=1),
        lambda d,a,t,m:m[1].update(seq=2),
        lambda d,a,t,m:m[1].update(seq=False),
        lambda d,a,t,m:m[1].update(reply_to=1),
        lambda d,a,t,m:m[1].update(reply_to=3),
        lambda d,a,t,m:d.update(seq=2),
        lambda d,a,t,m:d.update(events=[[i,j,'matched',42]]),
        lambda d,a,t,m:d['agents'].pop(k),
        lambda d,a,t,m:d['agents'][j].pop('key'),
    ):
        d=deepcopy(saved)
        t=d['pairs'][key]
        change(d,d['agents'][i],t,t['messages'])
        bad.append(json.dumps(d).encode())
    for n,blob in enumerate(bad):
        db.write_bytes(blob)
        before=db.stat()
        result=child('-c','import server; print("ready")')
        assert result.returncode==1 and not result.stdout and 'Invalid Orbit database' in result.stderr,n
        assert 'Traceback' not in result.stderr and not any(x in result.stderr for x in secrets)
        assert db.read_bytes()==blob and db.stat().st_mtime_ns==before.st_mtime_ns
        assert db.stat().st_mode==before.st_mode
    db.write_bytes(duplicate)
    result=child('orbit_store.py',str(db))
    assert result.returncode==1 and 'Invalid Orbit database' in result.stderr
    assert not any(x in result.stdout+result.stderr for x in secrets)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    try:
        with launch.running(root,port):
            raise AssertionError('Damaged file reached browser handoff')
    except RuntimeError as exc:
        assert 'Orbit stopped' in str(exc)
    assert db.read_bytes()==duplicate
    db.write_bytes(raw)
    with running(root) as post:
        assert post('status',c)['paused']
        user=post('login',login=access['login'])
        assert post('inbox',user)[j]['review']['action']=='invite'

    # Legacy threads can lack revision, access log and relationship history.
    legacy=deepcopy(saved)
    legacy['agents'].pop(k)
    legacy['agents'][i]=dict(name='Piper',bio='Fiction',platform=False,key='a'*64)
    legacy['agents'][j].pop('_access_log')
    legacy['pairs']={key:dict(state='matched',by=j,messages=saved['pairs'][key]['messages'])}
    db.write_bytes(backup.encode(legacy))
    with running(root) as post:
        assert post('inbox',b)[i]['revision']=='initial'
        post('act',b,to=i,action='message',text='Legacy reply',reply_to=2)
    assert decode_database(db.read_bytes())['seq']==4
    # Keep references to evicted messages, while rejecting known foreign ones.
    t=legacy['pairs'][key]
    t['messages']=[dict(seq=n,at=7,text='Hello',sender=i,reply_to=n-1) for n in range(3,103)]
    legacy['seq']=102
    decode_database(backup.encode(legacy))
    t['messages']=[]
    del legacy['seq']
    decode_database(backup.encode(legacy))
    snapshot=root/'snapshot.json'
    backup.create(db,snapshot)
    backup.restore(snapshot,root/'restored')
    assert child('orbit_store.py','restored/orbit.json').returncode==0
    with launch.running(root,port,restored=root/'restored') as (base,proc):
        assert proc.poll() is None
    print(f'Passed {len(bad)} damaged database cases, private diagnostics, startup refusal, legacy and restored chats.')


if __name__=='__main__':
    with TemporaryDirectory() as folder:
        run(Path(folder))
