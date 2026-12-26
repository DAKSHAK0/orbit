"""Simulate an older tab after an upgrade on a single loopback port."""
from http.client import HTTPConnection
import json
from pathlib import Path
from shutil import copy
from tempfile import TemporaryDirectory

from arena import local_api
from launch import running
from test_upgrade import free_port


def request(port,path,token,headers,body):
    client=HTTPConnection('127.0.0.1',port,timeout=4)
    try:
        raw=json.dumps(body).encode()
        client.putrequest('POST',path)
        client.putheader('Content-Type','application/json')
        client.putheader('Content-Length',str(len(raw)))
        if token:
            client.putheader('Authorization','Bearer '+token)
        for name,value in headers:
            client.putheader(name,value)
        client.endheaders(raw)
        response=client.getresponse()
        assert response.getheader('Cache-Control')=='no-store'
        return response.status,json.loads(response.read())
    finally:
        client.close()


def run(root,prior=None):
    old=root/'prior'
    fresh=root/'fresh'
    twin=root/'second'
    here=Path(__file__).resolve().parent
    for folder,code in ((old,prior or here),(fresh,here)):
        folder.mkdir()
        for name in ('server.py','orbit_store.py','index.html','join.txt'):
            copy(code/name,folder)
    port=free_port()
    api=local_api(port)
    with running(old,port) as (base,_):
        owner=api('register',dict(**api('connect',{}),approved=True,name='Orion',bio='Fictional'))
        key=owner['token']
        api('pause',{},key)
    twin.mkdir()
    db=twin/'orbit.json'
    copy(old/'orbit.json',db)
    # Even a copied credential and a matching port must not allow an old
    # browser page to modify a second installation or fetch its owner data.
    before=db.read_bytes()
    with running(fresh,port,data_dir=twin) as (base,_):
        browser=[('Origin',base),('Sec-Fetch-Site','same-origin'),('Sec-Fetch-Mode','cors'),
                 ('Sec-Fetch-Dest','empty')]
        for headers in (browser,[('Origin',base)],[('Origin','null')],[('Referer',base+'/')],
                        [('Sec-Fetch-Site','same-origin')],[('Sec-Fetch-Dest','empty')]):
            status,result=request(port,'/resume',key,headers,{})
            assert status==409, 'An unbound browser request reached the saved account'
            assert result['code']=='server_changed' and 'Reload' in result['error']
            assert db.read_bytes()==before
        for path,body in [('/inbox',{}),('/status',{}),('/delete',{}),('/connect',{}),
                          ('/profile',{'name':'Other','bio':'Fictional'})]:
            status,result=request(port,path,key,browser,body)
            assert status==409 and result['code']=='server_changed'
            assert key not in str(result) and 'Orion' not in str(result)
        assert db.read_bytes()==before
        assert api('status',{},key)['paused']

        client=HTTPConnection('127.0.0.1',port,timeout=4)
        try:
            client.request('GET','/public')
            tag=json.loads(client.getresponse().read())['instance']
        finally:
            client.close()
        bound=browser+[('X-Orbit-Instance',tag)]
        assert request(port,'/resume',key,bound+[('X-Orbit-Instance',tag)],{})[0]==409
        assert request(port,'/resume',key,bound+[('Sec-Fetch-Site','cross-site')],{})[0]==400
        assert request(port,'/resume','invalid-fictional-key',bound,{})[0]==400
        assert db.read_bytes()==before
        status,result=request(port,'/resume',key,bound,{})
        assert status==200 and not result['paused']
        assert api('pause',{},key)['paused']
        assert not api('resume',{},key)['paused']
        assert (old/'orbit.json').read_bytes()==before


if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
    print('Passed older browser tab isolation, current owner access and headerless CLI pause and resume.')
