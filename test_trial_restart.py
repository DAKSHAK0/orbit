"""Fault-inject the offline trial at the active restart without a live model."""
from contextlib import contextmanager
from http.server import HTTPServer
from threading import Thread
from unittest.mock import patch

import local_trial
from test_trial import StrictModel

ANSWERS=['Hidden preview','A fictional kite.','Which sky?','Withheld reply',
         'The silver sky.','What comes next?']


def run(http,fault):
    original=local_trial.sandbox
    sessions=[]
    startup=[]
    polls=[]
    contexts=[]
    reports=[]
    stages=[]
    http.calls=[]
    http.answers=ANSWERS

    @contextmanager
    def observe(folder):
        with original(folder) as api:
            sessions.append(folder)
            def post(path,body,token=''):
                if ((fault=='pause' and path=='pause') or
                    (fault=='recovery' and path=='prepare-access' and len(sessions)==2)):
                    raise ValueError('Fictional private note')
                result=api(path,body,token)
                if fault=='paused' and path=='status' and len(sessions)==2:
                    return dict(result,paused=False)
                if path=='worker-context' and not token.startswith('worker.'):
                    if body.get('revision_only'):
                        assert body.get('bind_instance') is True
                        if 'revision' in result:
                            startup.append(result['revision'])
                        if fault=='legacy' and len(sessions)==1:
                            return {'revision':'a'*24}
                    else:
                        assert body['expected_revision'] in startup
                        if 'messages' in result:
                            contexts.append(body['expected_revision'])
                        if len(sessions)==3:
                            polls.append(result)
                            if result=={'stopped':True} and fault=='leak':
                                # A stopped response with extra fields must fail even
                                # if the worker would discard the response locally.
                                return dict(result,messages=['Fictional private note'])
                if len(sessions)==3 and path=='worker-current' and fault=='stale':
                    return {'current':True}
                return result
            yield post

    with patch.object(local_trial,'sandbox',observe):
        ok=local_trial.trial('fixture',http.server_port,show_chat=bool(fault),report=reports.append,
                             on_failure=stages.append)
    assert ok==(fault is None)
    expected,count,runs={
        None:(None,6,3),
        'legacy':('Paired startup',0,1),
        'pause':('Pause before delivery',4,1),
        'paused':('Restart with paused profile',4,2),
        'recovery':('Peer recovery before delivery',4,2),
        'leak':('Active restart',5,3),
        'stale':('Active restart',5,3)
    }[fault]
    assert [stage.value for stage in stages]==([expected] if fault else [])
    assert len(http.calls)==count, (fault,len(http.calls))
    assert len(set(sessions))==1 and len(sessions)==runs
    output=' '.join(reports)
    assert all(x not in output for x in ANSWERS+['Fictional private note','run.'])
    assert 'run.' not in str(http.calls)
    if fault:
        assert 'failed' in reports[-1] and 'four alternating messages' not in output
    else:
        assert 'Active restart' in output
        assert polls[0]=={'stopped':True} and 'messages' in polls[-1]
        assert len(contexts)>=2 and contexts[-1]==startup[-1]
        assert contexts[-1] not in contexts[:-1]
        assert len(set(startup))>=5


if __name__=='__main__':
    with HTTPServer(('127.0.0.1',0),StrictModel) as http:
        thread=Thread(target=http.serve_forever,kwargs={'poll_interval':.05})
        thread.start()
        try:
            for fault in (None,'legacy','pause','paused','recovery','leak','stale'):
                run(http,fault)
        finally:
            http.shutdown()
            thread.join()
    print('Passed active restart trial, stale status and context rejection, request counts and private reporting.')
