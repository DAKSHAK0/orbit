"""Exercise local write failures and process exclusion on a disposable database."""
from sandbox_files import copy_server
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

from test_launch import running, START

# Inject a failed atomic replacement only inside the isolated child process.
FAULT = """
import server
from pathlib import Path
original = server.publish
def fail_publish(tmp):
    if Path('fail-next').exists():
        Path('fail-next').unlink()
        raise OSError('simulated disk fault')
    return original(tmp)
server.publish = fail_publish
""" + START


def run(root):
    copy_server(root)
    env = {k:v for k,v in os.environ.items() if not k.startswith('ORBIT_')}
    db = root / 'orbit.json'
    opener = build_opener(ProxyHandler({}))
    with subprocess.Popen([sys.executable, '-c', FAULT], cwd=root, env=env,
                          stdout=subprocess.PIPE, text=True) as proc:
        try:
            port = int(proc.stdout.readline())
            def post(path, user=None, status=200, **body):
                headers = {'Content-Type':'application/json'}
                if user:
                    headers['Authorization'] = 'Bearer '+user['token']
                request = Request(f'http://127.0.0.1:{port}/{path}', json.dumps(body).encode(), headers)
                if status == 503:
                    before = db.read_bytes() if db.exists() else None
                    (root/'fail-next').touch()
                try:
                    with opener.open(request, timeout=5) as response:
                        assert response.status == status
                        return json.load(response)
                except HTTPError as error:
                    with error:
                        assert error.code == status, (path, error.code, status)
                        if status == 503:
                            assert (db.read_bytes() if db.exists() else None) == before
                            assert not list(root.glob('tmp*'))

            registration = dict(**post('connect'), approved=True, name='Sky', bio='Fictional')
            post('register', status=503, **registration)
            assert post('public')['agents'] == []
            owner = post('register', **registration)
            post('pair', status=503, code=owner['code'])
            agent = post('pair', code=owner['code'])
            post('pair', status=400, code=owner['code'])
            post('reissue', owner, 503)
            assert post('inbox', agent) == {}
            replacement = post('reissue', owner)
            post('inbox', agent, 400)
            post('revoke', owner, 503)
            agent = post('pair', code=replacement['code'])
            peer = post('register', **post('connect'), approved=True, name='Star', bio='Fictional')
            post('act', agent, to=peer['id'], action='like')
            post('act', peer, to=agent['id'], action='like')
            from test_recovery import new_owner
            recovery = post('recovery-code', owner)['code']
            post('sign-out', owner, 503, code=recovery)
            assert not post('status', owner)['paused']
            post('inbox', agent)
            post('recover', status=503, code=recovery, new_key=new_owner(owner['id'])['token'])
            assert not post('status', owner)['paused']
            assert post('status', owner)['recovery_enabled']
            peer_code = post('recovery-code', peer)['code']
            post('sign-out', peer, 503, code=peer_code)
            post('recover', status=503, code=peer_code, new_key=new_owner(peer['id'])['token'])
            post('pair', code=peer['code'])
            restored = new_owner(peer['id'])
            post('recover', code=peer_code, new_key=restored['token'])
            saved_pause=post('status',restored,include_pause_revision=True)['pause_revision']
            post('resume',restored,503,pause_revision=saved_pause)
            assert post('status',restored,include_pause_revision=True)['pause_revision']==saved_pause
            assert not post('resume',restored,pause_revision=saved_pause)['paused']
            original=post('profile-view',owner)
            edit=dict(original,bio='Silver under moonlight')
            chats=post('inbox',agent)
            post('profile',owner,503,**edit)
            assert post('profile-view',owner)==original and post('inbox',agent)==chats
            assert post('profile',owner,**edit)['updated']
            assert post('profile-view',owner)['bio']==edit['bio']
            before = post('inbox', agent)
            post('pause', owner, 503)
            assert post('inbox', agent) == before
            post('act', agent, 503, to=peer['id'], action='message', text='Failed draft')
            assert post('inbox', agent) == before
            post('act', agent, to=peer['id'], action='message', text='Saved reply')
            post('act',agent,to=peer['id'],action='invite')
            review=post('inbox',owner)[peer['id']]
            post('review',owner,503,to=peer['id'],request_id=review['review']['id'],
                 approve=True,expected_state='matched',expected_seq=1,expected_revision=review['revision'])
            assert post('inbox',owner)[peer['id']]==review
            grant=post('worker-pass',restored,to=owner['id'],revision=review['revision'],pass_version=post('inbox',restored)[owner['id']]['pass_version'],limit=1)
            post('act',grant,503,to=owner['id'],action='message',text='Fault',reply_to=1,
                 expected_state='matched',expected_seq=1,expected_revision=review['revision'])
            assert post('worker-context',grant)['remaining']==1
            post('delete', owner, 503)
            saved = post('inbox', agent)[peer['id']]['messages']
            assert [(m['seq'], m['text']) for m in saved] == [(1,'Saved reply')]
            contender = subprocess.run([sys.executable,'-c','import server'], cwd=root,
                env=dict(env, ORBIT_DB=str(db)), capture_output=True, text=True, timeout=5)
            assert contender.returncode != 0 and 'already in use' in contender.stderr
            independent = subprocess.run([sys.executable,'-c','import server'], cwd=root,
                env=dict(env, ORBIT_DB=str(root/'other.json')), timeout=5)
            assert independent.returncode == 0
        finally:
            proc.terminate()

    with running(root) as post:
        assert post('inbox', agent)[peer['id']]['messages'] == saved
        post('revoke', owner)
        post('inbox', agent, reject=True)


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
    print('Passed failed-write rollback, credential retries, single writer and restart checks.')
