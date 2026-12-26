"""Run the real startup handshake without opening a browser or the user's database."""
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler
from launch import running, check_health, NoRedirect


class OtherService(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        self.server.paths.append(self.path)
        self.send_response(self.server.status)
        self.send_header('Location','/should-not-follow')
        self.end_headers()
        self.wfile.write(self.server.body)


def test(root):
    for name in ('server.py','orbit_store.py','index.html','join.txt'):
        shutil.copy(Path(__file__).with_name(name),root)
    # A service on the chosen port must never be mistaken for our new child.
    with HTTPServer(('127.0.0.1',0),OtherService) as http:
        thread=Thread(target=http.serve_forever,daemon=True)
        thread.start()
        try:
            http.paths=[]
            base=f'http://127.0.0.1:{http.server_port}'
            for status,body in ((200,b'{"ok":true}'),(200,b'{"ok":true,"launch_id":"old"}'),
                                (200,b'{"ok":true,"launch_id":"current","storage_mode":"private-path"}'),
                                (200,b'{"ok":true,"launch_id":"current","storage_mode":[]}'),
                                (200,b'{"ok":true,"launch_id":"current","storage_mode":"new","extra":0}'),
                                (200,b'not JSON'),(200,b' '*1025),(302,b'')):
                http.status,http.body=status,body
                assert not check_health(base,'current')
            assert http.paths==['/health']*8
            http.status,http.body=200,b'{"ok":true}'
            try:
                with running(root,http.server_port):
                    raise AssertionError('Unrelated listener accepted')
            except RuntimeError:
                pass
            assert not (root/'orbit.json').exists()
        finally:
            http.shutdown()
            thread.join()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    opener=build_opener(ProxyHandler({}),NoRedirect())
    with patch.dict(os.environ,{'http_proxy':'http://127.0.0.1:1','no_proxy':'','NO_PROXY':'',
                                'ORBIT_PORT':'1','ORBIT_HOST':'invalid','ORBIT_DB':'wrong.json','EMPTY':'1'}):
        with running(root,port) as (base,proc):
            assert not check_health(base,'stale')
            with opener.open(base+'/',timeout=3) as response:
                assert response.read()==(root/'index.html').read_bytes()
            with opener.open(base+'/public',timeout=3) as response:
                assert json.load(response)['agents']==[]
        assert proc.poll() is not None and not (root/'wrong.json').exists()


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:
        test(Path(folder))
    print('Passed isolated launcher, occupied port, wrong instance, redirect and proxy checks.')
