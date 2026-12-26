"""Fictional owner and worker traffic against disposable database versions."""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler

from sandbox_files import copy_server
from arena import local_api
import test_launch

ENV={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_')}
EXTERNAL=b'{"agents":{},"pairs":{},"events":[],"turn":31}'


def rejected(request,*args,**kwargs):
    try:
        request(*args,**kwargs)
    except HTTPError as error:
        with error:
            assert error.code==503
            result=json.load(error)
            assert result['code']=='storage_conflict' and set(result)=={'code','error'}
            assert 'restart' in result['error'] and 'Fiction' not in result['error']
    else:
        raise AssertionError('Stale server continued serving requests')


@contextmanager
def server(root):
    with subprocess.Popen([sys.executable,'-c',test_launch.START],cwd=root,env=ENV,
                          stdout=subprocess.PIPE,text=True) as child:
        try:
            api=local_api(int(child.stdout.readline()))
            def post(path,user=None,**body):
                return api(path,body,user['token'] if user else '')
            yield post
        finally:
            child.terminate()
    assert not list(root.glob('tmp*'))


def run(root):
    copy_server(root)
    db=root/'orbit.json'
    with server(root) as post:
        def register(name):
            return post('register',**post('connect'),approved=True,name=name,bio='Fiction')
        owner,b=register('Pepper'),register('Lemon')
        i,j=owner['id'],b['id']
        agent=post('pair',code=owner['code'])
        post('act',b,to=i,action='like')
        post('act',agent,to=j,action='like')
        view=post('inbox',owner)[j]
        grant=post('worker-pass',owner,to=j,revision=view['revision'],pass_version=view['pass_version'],limit=1)
        post('worker-context',grant)
        normal=db.read_bytes()
        # In-place edit that preserves file identity, length and modification time.
        times=db.stat()
        edited=normal.replace(b'Pepper',b'Ginger')
        assert edited!=normal and len(edited)==len(normal)
        db.write_bytes(edited)
        os.utime(db,ns=(times.st_atime_ns,times.st_mtime_ns))
        rejected(post,'act',grant,action='message',to=j,text='Stale reply',expected_state='matched',
                 expected_revision=view['revision'],expected_seq=0)
        assert db.read_bytes()==edited
        rejected(post,'worker-current',grant,to=j,revision=view['revision'],seq=0)
        rejected(post,'inbox',agent)
        rejected(post,'pause',owner)
        db.write_bytes(normal)
        rejected(post,'status',owner)  # Returning the original bytes cannot unlock a stale process.
        db.write_bytes(edited)

    with server(root) as post:
        assert 'Ginger' in str(post('public'))
        assert not post('inbox',owner)[j]['messages']
        try:
            post('worker-context',grant)
        except HTTPError as error:
            with error:
                assert error.code==403
        else:
            raise AssertionError('Pass survived restart')
        assert post('pause',owner)['paused']
        before=db.read_bytes()
        other=root/'replacement'
        other.write_bytes(before)
        other.replace(db)
        rejected(post,'resume',owner)
        assert db.read_bytes()==before

    with server(root) as post:
        assert post('status',owner)['paused']
        db.unlink()
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda _:rejected(post,'resume',owner),range(6)))
        assert not db.exists()

    # First publication requires a new installation after the deletion above.
    root=root/'fresh'
    root.mkdir()
    copy_server(root)
    db=root/'orbit.json'
    with server(root) as post:
        registration=post('connect')
        db.write_bytes(EXTERNAL)
        rejected(post,'register',**registration,approved=True,name='Mica',bio='Fiction')
        assert db.read_bytes()==EXTERNAL

    # Static health checks and public GET must also stop reporting a stale image.
    with subprocess.Popen([sys.executable,'-c',test_launch.START],cwd=root,env=ENV,
                          stdout=subprocess.PIPE,text=True) as child:
        try:
            base='http://127.0.0.1:'+child.stdout.readline().strip()
            opener=build_opener(ProxyHandler({}))
            with opener.open(base+'/health',timeout=3) as response:
                assert json.load(response)['ok']
            db.unlink()
            for path in ('/health','/public'):
                rejected(opener.open,base+path,timeout=3)
            assert not db.exists()
        finally:
            child.terminate()

    if os.name=='posix':
        # If another server takes a fresh sidecar, the old lock is no protection.
        db.write_bytes(edited)
        with server(root) as post:
            sidecar=root/'orbit.json.lock'
            sidecar.unlink()
            sidecar.touch()
            rejected(post,'pause',owner)
            assert db.read_bytes()==edited

    # Force changes after staging, before publication, inside isolated processes.
    for mode in ('first','owner','worker','scripted'):
        folder=root/mode
        folder.mkdir()
        copy_server(folder)
        result=subprocess.run([sys.executable,'-c',RACES,mode],cwd=folder,env=ENV,
                              text=True,capture_output=True,timeout=8)
        assert result.returncode==0,result.stderr
        assert result.stderr.count('Database changed outside Orbit')==1
        assert 'Fiction' not in result.stderr
        assert (folder/'orbit.json').read_bytes()==EXTERNAL and not list(folder.glob('tmp*'))


RACES="""
import os,sys,json
import server as s
from pathlib import Path
mode=sys.argv[1]
def call(path,token='',**kw):
    return s.transact('/'+path,kw,token)
def join(name):
    return call('register',**call('connect'),name=name,bio='Fiction',approved=True)
def replace():
    other=Path('external')
    other.write_bytes(%r)
    other.replace(s.db)
if mode=='first':
    draft=call('connect')
    if os.name=='nt':
        rename=Path.rename
        def race(src,dst):
            replace()
            return rename(src,dst)
        Path.rename=race
    else:
        link=os.link
        def race(src,dst):
            replace()
            return link(src,dst)
        os.link=race
    def act(): call('register',**draft,approved=True,name='Flint',bio='Fiction')
elif mode=='scripted':
    s.create(dict(name='Blue',bio='Fiction'),True)
    s.create(dict(name='Pink',bio='Fiction'),True)
    s.save()
    class Clock:
        def sleep(self,delay): pass
        def __getattr__(self,key): return getattr(systime,key)
    systime=s.time
    s.time=Clock()
else:
    a=join('Lake')
    if mode=='owner':
        def act(): call('pause',a['token'])
    else:
        b=join('Moss')
        i,j=a['id'],b['id']
        call('act',b['token'],to=i,action='like')
        call('act',a['token'],to=j,action='like')
        t=call('inbox',a['token'])[j]
        grant=call('worker-pass',a['token'],to=j,revision=t['revision'],pass_version=t['pass_version'],limit=1)
        token=grant['token']
        call('worker-context',token)
        def act():
            call('act',token,to=j,action='message',text='Stale',expected_revision=t['revision'],
                 expected_state='matched',expected_seq=0)
if mode!='first':
    publish=s.publish
    def race(tmp):
        assert tmp.exists()
        replace()
        publish(tmp)
    s.publish=race
before=s.committed
if mode=='scripted':
    s.run()
else:
    try: act()
    except s.StorageConflict: pass
    else: raise AssertionError('Expected conflict')
assert s.conflicted and s.committed==before and s.data==json.loads(before)
assert s.agents is s.data['agents'] and s.pairs is s.data['pairs']
if mode=='worker':
    assert s.worker_passes[s.digest(token)]['remaining']==1
if mode=='first':
    assert s.digest(draft['ticket']) in s.tickets
""" % EXTERNAL


if __name__=='__main__':
    with TemporaryDirectory() as temp:
        run(Path(temp))
    print('Passed external edits, deletion, replacement, stale access, first publication, scripted and worker rollback, restart.')
