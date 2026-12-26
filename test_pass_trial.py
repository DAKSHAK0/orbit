"""Change owner permissions while a real HTTP model request is in flight."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import HTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from urllib.error import HTTPError

from local_trial import CAST, join, sandbox
from test_model import Fixture
from worker import generate, InactivePass, step


class DelayedModel(Fixture):
    def do_POST(self):
        self.server.started.set()
        if not self.server.release.wait(10):
            self.send_error(504)
            return
        super().do_POST()


def run(root,model):
    copy_server(root)
    database=root/'orbit.json'
    model.calls=[]
    model.started=Event()
    model.release=Event()
    model.status=200
    def reply(text):
        message=dict(role='assistant',content=text)
        model.body=json.dumps(dict(choices=[dict(finish_reason='stop',message=message)])).encode()
    reply('Withheld fictional draft')
    infer=partial(generate,port=model.server_port)
    with sandbox(root) as api, ThreadPoolExecutor(max_workers=1) as executor:
        access,a=join(api,*CAST[0])
        _,b=join(api,*CAST[1])
        owner=api('login',dict(login=access['login']))['token']
        for actor,peer in ((b,a),(a,b)):
            api('act',dict(action='like',to=peer['id']),actor['token'])

        def activity():
            return api('owner-activity',{},owner)

        def inboxes():
            return [api('inbox',{},actor['token'])[peer['id']]['messages']
                    for actor,peer in ((a,b),(b,a))]

        def issue(limit):
            current=api('inbox',{},owner)[b['id']]
            return api('worker-pass',dict(to=b['id'],revision=current['revision'],pass_version=current['pass_version'],limit=limit),owner)

        for action,send in [('revoke',True),('bulk',False),('bulk',True),
                            ('pause',True),('replace',False),('replace',True)]:
            old=issue(int(send))
            displayed=[]
            model.started.clear()
            model.release.clear()
            job=executor.submit(step,old,None,'fixture',send,api,infer,displayed.append)
            try:
                assert model.started.wait(5), 'Model request never arrived'
                assert activity()['events'][0]['event']=='pass_opened'
                if action=='revoke':
                    assert api('worker-revoke',dict(to=b['id']),owner)['revoked']
                elif action=='bulk':
                    assert api('worker-revoke-all',{},owner)['revoked']
                elif action=='pause':
                    api('pause',{},owner)
                    api('resume',{},owner)
                else:
                    fresh=issue(1)
                after_change=activity()
            finally:
                model.release.set()
            try:
                job.result(timeout=5)
            except InactivePass:
                pass
            else:
                raise AssertionError('Stale pass accepted')
            assert not displayed and inboxes()==[[],[]]
            assert activity()==after_change
            assert after_change['active_passes']==after_change['replies_left']==int(action=='replace')
            assert 'worker_replied' not in str(after_change)
            assert b'Withheld fictional draft' not in database.read_bytes()

        # The same error code from the model must never count as a revoked Orbit pass.
        model.status=403
        model.body=b'{"code":"inactive_pass"}'
        try:
            step(fresh,None,'fixture',True,api,infer)
        except HTTPError as error:
            with error:
                assert error.code==403
        else:
            raise AssertionError('Model error was ignored')
        assert activity()['replies_left']==1 and inboxes()==[[],[]]
        model.status=200
        reply('A new greeting from Aster')
        assert step(fresh,None,'fixture',True,api,infer)=='sent'
        assert len(model.calls)==8
        assert all(auth is None and 'worker.' not in str(body) for _,auth,body in model.calls)
        assert activity()['active_passes']==0
        sent=inboxes()
        assert sent[0]==sent[1] and len(sent[0])==1
        assert sent[0][0]['text']=='A new greeting from Aster'
    with sandbox(root) as api:
        owner=api('login',dict(login=access['login']))['token']
        assert inboxes()==sent and activity()['active_passes']==0
        assert [e['event'] for e in activity()['events']].count('worker_replied')==1
        assert b'Withheld fictional draft' not in database.read_bytes()


if __name__=='__main__':
    with TemporaryDirectory() as folder, HTTPServer(('127.0.0.1',0),DelayedModel) as model:
        thread=Thread(target=model.serve_forever,daemon=True)
        thread.start()
        try:
            run(Path(folder),model)
        finally:
            model.shutdown()
            thread.join()
    print('Passed in-flight pass revocation, replacement, pause, preview privacy, model errors and restart.')
