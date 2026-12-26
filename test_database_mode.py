"""Exercise the launcher and stale-tab checks with disposable local data."""
from pathlib import Path
from shutil import copy
from tempfile import TemporaryDirectory
from urllib.request import Request, ProxyHandler, build_opener
from urllib.error import HTTPError
import json
import re
from test_marker import child

from arena import local_api
from backup import create, restore
from launch import running, NoRedirect
from test_upgrade import free_port


def run(root):
    source=root/'fictional-folder'
    fresh=root/'update'
    for folder in (source,fresh):
        folder.mkdir()
        for name in ('server.py','orbit_store.py','index.html','join.txt'):
            copy(Path(__file__).with_name(name),folder)

    opener=build_opener(ProxyHandler({}),NoRedirect())
    def get(base,route):
        with opener.open(base+route,timeout=3) as response:
            assert response.headers['Cache-Control']=='no-store'
            return json.load(response)

    seen=set()
    scopes=[]
    def check(base,mode):
        health=get(base,'/health')
        assert set(health)=={'ok','storage_mode','launch_id'}
        info=get(base,'/public')
        assert set(info)=={'agents','events','storage_mode','instance','browser_id'}
        scope=info['browser_id']
        assert re.fullmatch('[0-9a-f]{32}',scope) and scope!=info['instance']
        scopes.append(scope)
        assert info['storage_mode']==health['storage_mode']==mode
        tag=info['instance']
        assert re.fullmatch('[0-9a-f]{32}',tag)
        assert tag!=health['launch_id'] and tag not in seen
        seen.add(tag)
        assert 'fictional-folder' not in str(info)+str(health)
        assert 'Private dialogue' not in str(info)+str(health)
        return tag

    port=free_port()
    announcements=[]
    with running(source,port,announce=announcements.append) as (base,_):
        old=check(base,'new')
        api=local_api(port)
        owner=api('register',dict(**api('connect',{}),approved=True,name='Fictional Comet',bio='Stargazer'))
        api('pause',{},owner['token'])
        assert get(base,'/public')['instance']==old
        assert get(base,'/public')['storage_mode']=='new'
    db=source/'orbit.json'
    before=db.read_bytes()
    # Two independent test copies have identical credentials. Even a valid
    # key must not carry an action into the second database from a stale tab.
    twin=root/'test-only-copy'
    twin.mkdir()
    copy(db,twin/'orbit.json')
    with running(source,port,announce=announcements.append) as (base,_):
        current=check(base,'existing')
        # The saved key is still valid, but this specific tab is obsolete.
        def resume(tag):
            req=Request(base+'/resume',b'{}',{'Content-Type':'application/json',
                        'Authorization':'Bearer '+owner['token'],'X-Orbit-Instance':tag})
            with opener.open(req,timeout=3) as response:
                return json.load(response)
        for wrong in (old,'unknown',''):
            try:
                resume(wrong)
            except HTTPError as exc:
                with exc:
                    assert exc.code==409 and json.load(exc)=={'code':'server_changed'}
            else:
                raise AssertionError('Stale tab changed the roster')
        assert db.read_bytes()==before
        assert api('status',{},owner['token'])['paused']
        assert not resume(current)['paused']
    with running(fresh,port,data_dir=source,announce=announcements.append) as (base,_):
        check(base,'existing')
    with running(fresh,port,data_dir=twin,announce=announcements.append) as (base,_):
        check(base,'existing')
        assert api('status',{},owner['token'])['paused']
        try:
            resume(current)
        except HTTPError as exc:
            with exc:
                assert exc.code==409 and json.load(exc)=={'code':'server_changed'}
        else:
            raise AssertionError('Stale tab resumed a different database')
        assert (twin/'orbit.json').read_bytes()==before
    snapshot=root/'snapshot.json'
    create(db,snapshot)
    recovered=root/'recovered'
    restore(snapshot,recovered)
    with running(fresh,port,restored=recovered,announce=announcements.append) as (base,_):
        check(base,'restored')
    assert scopes[0]==scopes[1]==scopes[2]
    assert len(set(scopes))==3
    assert scopes[0] not in db.read_text()
    assert (source/'orbit.json.browser-id').read_text() not in str(scopes)
    assert announcements==['New database','Existing database','Existing database','Existing database','Restored copy']
    assert not (fresh/'orbit.json').exists()
    # A malformed namespace must not silently reassign browser credentials.
    sidecar=source/'orbit.json.browser-id'
    prior=db.read_bytes()
    for value in (b'',b'Fictional private data',b'Z'*64):
        sidecar.write_bytes(value)
        result=child(source)
        assert result.returncode and 'Cannot open browser identifier' in result.stderr
        assert 'Fictional' not in result.stderr and 'Traceback' not in result.stderr
        assert db.read_bytes()==prior and sidecar.read_bytes()==value


if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
    print('Passed browser namespace continuity and corruption handling, database mode reporting, fresh and existing installs, restore, same-port database switch, stale-tab rejection and authorized resume.')
