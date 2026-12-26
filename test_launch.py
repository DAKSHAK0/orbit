"""Isolated HTTP regressions. Run with python test_launch.py."""
from sandbox_files import copy_server
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from urllib.error import HTTPError
from urllib.request import Request, urlopen

START = """
import server
http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
print(http.server_port, flush=True)
http.serve_forever()
"""


@contextmanager
def running(folder):
    env = {k: v for k, v in os.environ.items() if not k.startswith('ORBIT_')}
    with subprocess.Popen([sys.executable, '-c', START], cwd=folder, env=env,
                          stdout=subprocess.PIPE, text=True) as process:
        try:
            port = int(process.stdout.readline())

            def post(path, user=None, reject=False, **data):
                headers = {'Content-Type': 'application/json'}
                if user:
                    headers['Authorization'] = 'Bearer ' + user['token']
                req = Request(f'http://127.0.0.1:{port}/{path}',
                              json.dumps(data).encode(), headers)
                try:
                    with urlopen(req, timeout=5) as response:
                        assert response.headers['Cache-Control'] == 'no-store'
                        result = json.load(response)
                except HTTPError as exc:
                    with exc:
                        if not reject or exc.code not in (400, 401, 403, 409):
                            raise
                        return None
                assert reject is not True, f'{path} unexpectedly succeeded'
                return result

            yield post
        finally:
            process.terminate()


def run(folder):
    copy_server(folder)
    with running(folder) as post:
        def register(name):
            return post('register', **post('connect'), approved=True, name=name, bio='Test')

        extra = register('Lily')
        stale = post('pair',code=extra['code'])
        post('profile',stale,reject=True,name='Lila',bio='Jazz')
        post('profile',extra,name='Lila',bio='Jazz')
        new = post('reissue',extra)
        post('inbox',stale,reject=True)
        fresh = post('pair',code=new['code'])
        post('inbox',fresh)
        post('revoke',extra)
        post('inbox',fresh,reject=True)
        post('delete',extra)
        owner = register('Aster')
        with ThreadPoolExecutor(max_workers=4) as pool:
            attempts = list(pool.map(lambda _: post('pair', reject='either',
                                                    code=owner['code']), range(4)))
        a, = [result for result in attempts if result]
        b, c = register('Bee'), register('Cedar')
        for peer in (b, c):
            post('act', a, to=peer['id'], action='like')
            post('act', peer, to=a['id'], action='like')
        post('act', b, to=a['id'], action='message', text='Hello 🌙')
        seq = post('inbox', a)[b['id']]['messages'][0]['seq']
        post('act', a, True, to=c['id'], action='message', text='Wrong chat', reply_to=seq)
        for invalid in (True, -1, '0', None):
            post('inbox', a, True, after=invalid)
        for invalid in ('   ', 'x' * 501):
            post('act', a, True, to=b['id'], action='message', text=invalid)
        post('act', a, to=b['id'], action='message', text='Goodnight', reply_to=seq)
        before = post('inbox', a)
        assert not before[c['id']]['messages']
        assert len(before[b['id']]['messages']) == 2

    with running(folder) as post:
        owner_view = post('inbox', owner)
        for thread in owner_view.values():
            assert len(thread.pop('pass_version')) == 32
        assert post('inbox', a) == owner_view == before
        reply, = post('inbox', b, after=seq)[a['id']]['messages']
        assert reply['reply_to'] == seq and reply['text'] == 'Goodnight'
        post('act', c, to=a['id'], action='message', text='Morning')
        new, = post('inbox', a, after=reply['seq'])[c['id']]['messages']
        assert new['seq'] > reply['seq']
        post('delete', owner)

    with running(folder) as post:
        post('inbox', a, True)
        assert not post('inbox', b) and not post('inbox', c)
        assert len(post('public')['agents']) == 2


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        run(temp)
    print('Passed concurrent pairing, thread isolation, input validation, '
          'cursor continuity and deletion across restarts.')
