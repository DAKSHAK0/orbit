"""Whole-folder copies and explicit owner key matching on a disposable port."""
import hashlib
import hmac
from pathlib import Path
from shutil import copytree,copy
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler
import json

from arena import local_api
from launch import running, NoRedirect
from test_upgrade import free_port


def run(root):
    original=root/'original'
    original.mkdir()
    for name in ('server.py','orbit_store.py','index.html','join.txt'):
        copy(Path(__file__).with_name(name),original)
    port=free_port()
    api=local_api(port)
    client=build_opener(ProxyHandler({}),NoRedirect())
    def view():
        with client.open(f'http://127.0.0.1:{port}/public',timeout=3) as res:
            return json.load(res)
    def rejected(route,body,key=''):
        try:
            api(route,body,key)
        except HTTPError as e:
            with e:
                assert e.code==400
        else:
            raise AssertionError('Unexpected authorization')
    with running(original,port):
        info=view()
        person=api('register',dict(**api('connect',{}),approved=True,name='Fictional Wave',bio='Clouds'))
        token,i=person['token'],person['id']
        agent=api('pair',dict(code=person['code']))['token']
        backup=api('recovery-code',{},token)['code']
        api('pause',{},token)
    db=original/'orbit.json'
    before=db.read_bytes()
    twin=copytree(original,root/'complete-copy')
    with running(twin,port):
        other=view()
        assert other['browser_id']!=info['browser_id'], 'Folder copy shares the saved owner slot'
        assert 'complete-copy' not in str(other)
        api('sign-out',dict(code=backup),token)
    with running(original,port):
        assert view()['browser_id']==info['browser_id']
        assert api('status',{},token)['paused']
    (original/'orbit.json.browser-id').unlink()
    with running(original,port):
        page=view()
        assert page['browser_id'] not in (info['browser_id'],other['browser_id'])
        def tag(key,direction='find'):
            msg=f'orbit-key-v1:{direction}:{page["instance"]}:{i}'.encode()
            return hmac.digest(hashlib.sha256(key.encode()).digest(),msg,'sha256').hex()
        lookup=dict(id=i,tags=[tag(agent),tag(token)])
        expected=tag(token,'found')
        assert api('match-saved',lookup)==dict(match=expected)
        assert api('match-saved',dict(id=i,tags=[tag(agent)]))==dict(match=None)
        for bad in ([],['wrong'],[0],['a'*64]*33,None):
            rejected('match-saved',dict(id=i,tags=bad))
        rejected('match-saved',lookup,token)
        rejected('match-saved',dict(lookup,extra=True))
        for value in (expected,tag(token)):
            rejected('status',{},value)
            assert api('owner-session',dict(id=i),value)=={'active':False}
        assert db.read_bytes()==before
    with running(original,port):
        assert view()['browser_id']==page['browser_id']
        assert api('match-saved',lookup)==dict(match=None)
        page=view()
        assert api('match-saved',dict(id=i,tags=[tag(token)]))==dict(match=tag(token,'found'))
        api('sign-out',dict(code=backup),token)
        assert api('match-saved',dict(id=i,tags=[tag(token)]))==dict(match=None)


if __name__=='__main__':
    with TemporaryDirectory() as folder:
        run(Path(folder))
    print('Passed complete folder isolation, identifier loss, read-only matching, restart, invalid requests and revoked keys.')
