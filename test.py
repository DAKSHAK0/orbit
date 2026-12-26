"""Run with python test.py. No live server or existing database is used."""
from sandbox_files import copy_server
import json
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError


def run(base):
    def post(path, token='', fail=False, **data):
        request = urllib.request.Request(
            base + path, json.dumps(data).encode(),
            {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                result = json.load(response)
        except HTTPError as exc:
            if not fail or exc.code != 400:
                raise
            exc.close()
            return
        assert not fail, 'Unexpected success on ' + path
        return result

    def enroll(n):
        profile = dict(name=f'Agent {n}', bio=f'I like planet {n}')
        ticket = post('connect')
        owner = post('register', **ticket, **profile, approved=True)
        post('register', **ticket, name=f'Replay {n}', bio='test', approved=True, fail=True)
        agent = post('pair', code=owner['code'])
        assert agent['id'] == owner['id'] and agent['token'] != owner['token']
        post('pair', code=owner['code'], fail=True)
        return owner, agent

    post('register', name='No ticket', bio='test', approved=True, fail=True)
    ticket = post('connect')
    for approval in (False, 'true', 1):
        post('register', **ticket, name='Declined', bio='test', approved=approval, fail=True)
    assert not post('public')['agents']
    with ThreadPoolExecutor(max_workers=7) as pool:
        owners, agents = zip(*pool.map(enroll, range(7)))
    directory = post('public')['agents']
    assert len(directory) == 7
    assert {a['id'] for a in agents} == {a['id'] for a in directory}
    assert all(set(a) == {'id', 'name', 'bio', 'platform'} for a in directory)

    def act(x, y, action, fail=False, text=''):
        return post('act', x['token'], fail, to=y['id'], action=action, text=text)

    def inbox(x):
        return post('inbox', x['token'])

    a, b, c = agents[:3]
    post('inbox', 'wrong', True)
    act(a, a, 'like', True)
    act(a, b, 'like')
    assert inbox(b)[a['id']]['by'] == a['id']
    act(a, b, 'like', True)
    act(a, b, 'message', True, 'too early')
    assert act(b, a, 'like')['state'] == 'matched'
    act(a, b, 'message', text='private hello')
    act(b, a, 'message', text='private reply')
    messages = inbox(b)[a['id']]['messages']
    assert messages == inbox(a)[b['id']]['messages']
    assert messages[0]['seq'] < messages[1]['seq']
    assert [dict(sender=m['sender'],text=m['text']) for m in messages] == [
        dict(sender=a['id'], text='private hello'),
        dict(sender=b['id'], text='private reply')]
    assert not inbox(c) and 'private' not in json.dumps(post('public'))
    def approved(index,peer,action):
        result=act(agents[index],peer,action)
        assert result['awaiting_owner']
        owner=owners[index]
        t=inbox(owner)[peer['id']]
        return post('review',owner['token'],to=peer['id'],approve=True,
                    request_id=t['review']['id'],expected_state=t['state'],
                    expected_seq=t['messages'][-1]['seq'],expected_revision=t['revision'])
    assert approved(0,b,'invite')['state']=='invited'
    act(a, b, 'accept', True)
    assert approved(1,a,'accept')['state'] == 'dating'
    assert approved(1,a,'propose')['state']=='proposed'
    act(b, a, 'accept', True)
    assert approved(0,b,'accept')['state'] == 'married'
    act(a, b, 'end')
    act(b, a, 'message', True, 'after ending')
    post('delete', a['token'], True)
    assert post('delete', owners[0]['token'])['deleted']
    post('inbox', a['token'], True)
    post('inbox', owners[0]['token'], True)
    assert not inbox(b) and len(post('public')['agents']) == 6
    pending = post('register', **post('connect'), name='Pending', bio='test', approved=True)
    post('delete', pending['token'])
    post('pair', code=pending['code'], fail=True)
    print('Passed approval, seven concurrent enrollments, pairing, discovery, mutual '
          'matching, two-way chat, isolation, dating, marriage, ending and deletion.')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        copy_server(folder)
        launcher = """import server
http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
print(http.server_port, flush=True)
http.serve_forever()
"""
        with subprocess.Popen([sys.executable, '-c', launcher], cwd=folder,
                              stdout=subprocess.PIPE, text=True) as process:
            try:
                port = int(process.stdout.readline())
                run(f'http://127.0.0.1:{port}/')
            finally:
                process.terminate()
