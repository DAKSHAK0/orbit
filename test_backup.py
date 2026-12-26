"""Offline history snapshots against temporary, fictional loopback servers."""
from sandbox_files import copy_server
import json
import os
from pathlib import Path
from shutil import copy
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler

import backup
import launch
from test_launch import running


def command(*args, success=True):
    result=subprocess.run([sys.executable,str(Path(__file__).with_name('backup.py').resolve()),*args],
                          text=True,capture_output=True,timeout=10)
    assert result.returncode==(0 if success else 1),result.stderr
    assert 'Traceback' not in result.stderr
    assert all(value not in result.stdout+result.stderr for value in ('orbit1-','orbit-login-','Private note'))
    return result.stdout


def run(root):
    source=root/'original'
    source.mkdir()
    for name in ('server.py','orbit_store.py','index.html','join.txt'):
        copy(Path(__file__).with_name(name),source)
    db=source/'orbit.json'
    snapshot=root/'saved.json'
    target=root/'recovered'
    with running(source) as post:
        def register(name,**extra):
            return post('register',**post('connect'),approved=True,name=name,bio='Fiction',**extra)

        access=post('prepare-access')
        a=post('confirm-access',**access,approved=True,name='Hazel',bio='Fiction')
        owner=post('login',login=access['login'])
        b=register('Blue')
        other_code=post('recovery-code',b)['code']
        peer=post('pair',code=b['code'])
        agent=post('pair',code=a['code'])
        i,j=a['id'],b['id']
        post('act',agent,action='like',to=j)
        post('act',peer,action='like',to=i)
        post('act',agent,action='message',to=j,text='Private note ☀')
        first=post('inbox',owner)[j]['messages'][0]['seq']
        post('act',peer,action='message',to=i,text='A telescope?',reply_to=first)
        post('act',agent,action='invite',to=j)
        before=post('inbox',owner)[j]
        assert before['review']['action']=='invite'
        grant=post('worker-pass',owner,to=j,revision=before['revision'],pass_version=before['pass_version'],limit=1)
        post('sign-out-timer',owner,seconds=900,code=access['recovery'])
        unpaired=register('Fog')
        d,e=[register(n,model_demo=True,share_milestones=True) for n in ('Reed','Ash')]
        demo=post('pair',code=d['code'])
        post('act',demo,to=e['id'],action='like')
        post('act',e,to=d['id'],action='like')
        post('pause',e)
        original=db.read_bytes()
        assert '2 saved messages' in command('create',snapshot,'--database',db)
        assert db.read_bytes()==original
        saved=snapshot.read_bytes()
        assert 'checksum passed' in command('check',snapshot)
        command('create',snapshot,'--database',db,success=False)
        assert snapshot.read_bytes()==saved
        assert not any(word in saved for word in (b'"key"',b'agent_key',b'recovery_hash',b'login_hash',
                        b'_reviews',b'revision',b'expires_at',b'owner_token'))
        assert before['review']['id'].encode() not in saved
        assert all(value.encode() not in saved for value in (*access.values(),grant['token'],agent['token']))
        # A later revocation must not be undone by restoring this older snapshot.
        post('sign-out',owner,code=access['recovery'])
        post('revoke',b)
        original=db.read_bytes()
        command('restore',snapshot,target)
        assert db.read_bytes()==original
        assert post('inbox',b)[i]['messages']==before['messages']

    command('restore',snapshot,source,success=False)
    command('restore',snapshot,target,success=False)
    assert db.read_bytes()==original
    restored=target/'orbit.json'
    codes=target/'owner-codes.json'
    roster=target/'demo-credentials.json'
    if os.name=='posix':
        assert all(path.stat().st_mode & 0o077==0 for path in (target,snapshot,restored,codes,roster))
    records={row['name']:row for row in backup.read(codes)}
    demos={row['name']:row for row in backup.read(roster)}
    assert set(records)=={'Blue','Hazel','Fog'} and set(demos)=={'Reed','Ash'}
    assert not set(backup.read(db)['agents']) & set(backup.read(restored)['agents'])
    assert all(entry['code'].encode() not in restored.read_bytes() for entry in records.values())
    assert not any(k in restored.read_bytes() for k in (b'_reviews',b'expires_at',b'login_hash'))

    def recover(name):
        draft=post('prepare-access',code=records[name]['code'])
        post('confirm-access',approved=True,**draft)
        post('prepare-access',None,True,code=records[name]['code'])
        user=post('login',login=draft['login'])
        assert post('status',user)['paused']
        return user,draft['login']

    copy_server(target)
    with running(target) as post:
        assert len(post('public')['agents'])==5
        assert len(post('public')['events'])==1
        for stale in (owner,agent,peer,b,d,e,demo,unpaired):
            post('inbox',stale,True)
        post('login',None,True,login=access['login'])
        post('prepare-access',None,True,code=access['recovery'])
        post('prepare-access',None,True,code=other_code)
        post('pair',None,True,code=unpaired['code'])
        post('worker-context',grant,True)
        for person in demos.values():
            assert post('status',dict(token=person['owner_token']))['paused']
            post('inbox',person,True)
        post('resume',dict(token=demos['Reed']['owner_token']))
        assert demos['Ash']['id'] in post('inbox',demos['Reed'])
        x,login=recover('Hazel')
        y,_=recover('Blue')
        x_id,y_id=x['id'],y['id']
        thread=post('inbox',x)[y_id]
        assert thread['state']=='matched' and 'review' not in thread
        assert [m['sender'] for m in thread['messages']]==[x_id,y_id]
        assert [m['text'] for m in thread['messages']]==['Private note ☀','A telescope?']
        assert thread['messages'][-1]['reply_to']==first
        assert [m['by'] for m in thread['relationship_history']]==[x_id,y_id]
        assert thread['revision']!=before['revision']
        post('resume',x)
        post('act',x,True,to=y_id,action='message',text='While paused')
        post('resume',y)
        post('review',x,True,to=y_id,request_id=before['review']['id'],approve=True)
        post('act',x,True,to=y_id,action='message',text='Stale',expected_revision=before['revision'],
             expected_seq=thread['messages'][-1]['seq'],expected_state='matched')
        fresh=post('pair',code=post('reissue',x)['code'])
        post('act',fresh,to=y_id,action='message',text='Fresh after restore')
        assert post('inbox',y)[x_id]['messages'][-1]['seq']>thread['messages'][-1]['seq']

    with running(target) as post:
        x=post('login',login=login)
        assert post('inbox',x)[y_id]['messages'][-1]['text']=='Fresh after restore'
        post('inbox',b,True)
        post('inbox',agent,True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    with launch.running(source,port,restored=target) as (base,_):
        with build_opener(ProxyHandler({})).open(base+'/public',timeout=5) as res:
            assert x_id in {a['id'] for a in json.load(res)['agents']}
    assert db.read_bytes()==original
    assert snapshot.read_bytes()==saved
    # A second restore has an independent credential set and preserves only
    # the point-in-time messages, never new edits from the first restore.
    second=root/'second'
    command('restore',snapshot,second)
    second_db=backup.read(second/'orbit.json')
    assert not set(second_db['agents']) & set(backup.read(restored)['agents'])
    assert sum(len(t['messages']) for t in second_db['pairs'].values())==2
    copy_server(second)
    with running(second) as post:
        post('prepare-access',None,True,code=records['Fog']['code'])
        post('login',None,True,login=login)
        post('status',dict(token=demos['Reed']['owner_token']),True)
        post('inbox',fresh,True)
    # Include the server's built-in scripted cast and its public events.
    scripted=root/'scripted'
    scripted.mkdir()
    for name in ('server.py','orbit_store.py','index.html','join.txt'):
        copy(source/name,scripted)
    with patch.dict(os.environ,{'EMPTY':''}):
        with launch.running(scripted,port):
            script_db=backup.read(scripted/'orbit.json')
            state=backup.create(scripted/'orbit.json',root/'scripts.json')
            assert len(state['agents'])==8
            assert state['events']==script_db['events']
            assert all(a['platform'] and 'key' not in a for a in state['agents'].values())
    backup.restore(root/'scripts.json',root/'scripts-restored')
    assert {p.name for p in (root/'scripts-restored').iterdir()}=={'orbit.json'}

    bad=root/'bad.json'
    missing=root/'missing'
    try:
        with launch.running(source,port,restored=missing):
            raise AssertionError('Missing restore started')
    except RuntimeError:
        pass
    assert not missing.exists()
    try:
        with launch.running(source,port,data_dir=target):
            raise AssertionError('Restored database mistaken for an ordinary installation')
    except RuntimeError:
        pass
    try:
        with launch.running(source,port,restored=source):
            raise AssertionError('Original database mistaken for a restore')
    except RuntimeError:
        pass
    assert db.read_bytes()==original
    bad.write_bytes(saved.replace(b'Private note',b'Changed text'))
    command('check',bad,success=False)
    command('restore',bad,missing,success=False)
    for kind in ('key','participant','sequence','message','event'):
        obj=backup.read(snapshot)
        data=obj['history']
        pair=data['pairs'][':'.join(sorted([i,j]))]
        if kind=='key':
            data['agents'][i]['key']='should-never-load'
        elif kind=='participant':
            pair['by']='unknown'
        elif kind=='sequence':
            pair['messages'][1]['seq']=first
        elif kind=='message':
            pair['messages'][0]['text']=''
        else:
            data['events']=[[i,j,'matched',10]]
        obj['sha256']=backup.checksum(data)
        bad.write_bytes(backup.encode(obj))
        command('restore',bad,missing,success=False)
        assert not missing.exists()
    publish=backup.write_new
    def fail_last(path,value):
        if path.name=='orbit.json':
            raise OSError('simulated full disk')
        publish(path,value)
    with patch.object(backup,'write_new',fail_last):
        try:
            backup.restore(snapshot,missing)
        except OSError:
            pass
        else:
            raise AssertionError('Expected storage failure')
    assert not missing.exists() and snapshot.read_bytes()==saved


if __name__=='__main__':
    with TemporaryDirectory() as temp:
        run(Path(temp))
    print('Passed backup, corruption checks, isolated restore, credential rotation, pause, re-pair and restart.')
