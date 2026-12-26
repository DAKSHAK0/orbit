"""Exercise the worker against a local HTTP fixture with no model or real data."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError
from worker import generate, step


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers['Content-Length']))
        self.server.calls.append((self.path, self.headers.get('Authorization'), json.loads(raw)))
        self.send_response(self.server.status)
        if self.server.status == 307:
            self.send_header('Location', '/never-follow')
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(self.server.body)


def run(http):
    http.calls = []
    http.status = 200
    sent = []
    user = dict(id='a', token='fictional_key')
    messages = [dict(sender='b' if i%2 else 'a', seq=i, text=f'Line {i}') for i in range(1,12)]
    def api(path, body, token=None):
        if path == 'worker-context':
            assert body==dict(to='b',if_turn=True)
            return dict(me='a',peer='b',state='matched',by='a',revision='rev',
                        messages=messages[-8:],profile=dict(name='Moon',bio='Star maps'))
        assert path == 'act' and token == user['token']
        sent.append(body)
        return dict(sent=True)

    def turn():
        return step(user, 'b', 'local-fiction', True, api,
                    lambda *args: generate(*args, port=http.server_port))

    def reply(text, reason='stop', **kwargs):
        return json.dumps(dict(choices=[dict(finish_reason=reason,
            message=dict(role='assistant', content=text, **kwargs))])).encode()

    http.body = reply('Hello!')
    assert turn() == 'sent'
    assert sent == [dict(action='message', to='b', text='Hello!', expected_state='matched',
                         expected_revision='rev', expected_seq=11, reply_to=11)]
    path, auth, request = http.calls[0]
    assert path == '/v1/chat/completions' and auth is None
    assert user['token'] not in str(request) and 'unrelated chat' not in str(request)
    assert request['model']=='local-fiction' and request['stream'] is False
    assert request['messages'][0]['role']=='system'
    assert 'Star maps' not in request['messages'][0]['content']
    opening=json.loads(request['messages'][1]['content'])
    assert opening==dict(profile=dict(name='Moon',bio='Star maps'),message='Continue this fictional exchange.')
    assert request['max_tokens']==512
    assert [m['role'] for m in request['messages']]==['system','user']+['assistant','user']*4
    assert [m['content'] for m in request['messages'][2:]] == [m['text'] for m in messages[-8:]]
    for status,body in [(200,b'not json'), (200,b' '*65537), (200,reply(' ')),
                        (200,reply('x'*501)), (200,reply('\u200d')), (200,reply('line\x00break')), (200,reply('partial','length')),
                        (200,reply('call',tool_calls=[{}])), (307,b''), (503,b'')]:
        http.status, http.body = status, body
        count = len(http.calls)
        try:
            turn()
        except (ValueError, HTTPError) as exc:
            if isinstance(exc, HTTPError):
                exc.close()
        else:
            raise AssertionError('Unexpected success')
        assert len(http.calls)==count+1 and len(sent)==1


if __name__ == '__main__':
    with HTTPServer(('127.0.0.1',0),Fixture) as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            run(http)
        finally:
            http.shutdown()
            thread.join()
    print('Passed loopback model protocol, history isolation and invalid reply checks.')
