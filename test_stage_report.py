"""Report only fixed trial stages, even when an offline response contains private data."""
from contextlib import redirect_stdout
from http.server import HTTPServer
import io
import json
import subprocess
from threading import Thread
from unittest.mock import patch

import readiness
from test_model_id import Model, ALIAS, EXPECTED, SWITCH, DRAFT, DECISION, response
from test_trial_restart import ANSWERS

KEY='conversation_failure_stage'
PRIVATE='worker.'+'p'*43
FLAGS=('--conversation','--report-stage')


def check_output(report,expected):
    assert report[KEY]==expected
    for args in ([],['--json']):
        out=io.StringIO()
        with patch.object(readiness,'assess',return_value=report),redirect_stdout(out):
            assert readiness.main(['--model',ALIAS,*args])==1
        text=out.getvalue()
        assert expected in text
        if args:
            assert json.loads(text)==report
        assert all(x not in text for x in [ALIAS,EXPECTED,SWITCH,DRAFT,PRIVATE,'run.',*ANSWERS])


def protocol():
    # The child channel must contain exactly one enumerated name or fail closed.
    def dispatch(script,*args):
        return readiness.execute(script,*args) if '--conversation' in args else 0
    for raw in (b'',b'UNKNOWN\n',b'PAUSE\n'+PRIVATE.encode(),b'PAUSE\nPREVIEW\n',b'\xff\n'):
        with patch.object(readiness.subprocess,'run') as child:
            child.return_value=subprocess.CompletedProcess([],1,stdout=raw)
            report=readiness.assess(ALIAS,runner=dispatch)
            assert child.call_args.kwargs['stderr']==subprocess.DEVNULL
            check_output(report,'unavailable')
    for stage in readiness.Stage:
        with patch.object(readiness.subprocess,'run') as child:
            child.return_value=subprocess.CompletedProcess([],1,stdout=stage.name.encode()+b'\r\n')
            assert readiness.assess(ALIAS,runner=dispatch)[KEY]==stage.value
    for args in [('--report-stage',),(*FLAGS,'--show-chat')]:
        assert readiness.execute('check_local.py',*args,'--model',ALIAS,'--model-port','1')==2
    assert KEY not in readiness.assess(runner=lambda *_:0)
    assert KEY not in readiness.assess(ALIAS,runner=lambda *_:1)


def trial_cases(model):
    def dispatch(script,*args):
        return readiness.execute(script,*args) if script=='check_local.py' else 0
    rows=['Private protocol',DECISION,*ANSWERS]
    stages=['Preview','Message 1','Message 2','Reply pass revocation',
            'Message 3 with a fresh reply pass','Message 4']
    for index,label in enumerate(stages,2):
        model.calls=[]
        model.queue=[response(EXPECTED,text) for text in rows[:index]]
        mismatch=index%2==1
        model.queue.append(response(SWITCH,DRAFT) if mismatch else response(EXPECTED,''))
        report=readiness.assess(ALIAS,model.server_port,dispatch,expected_model=EXPECTED)
        assert not model.queue and len(model.calls)==index+1
        assert all(auth is None for _,auth,_ in model.calls)
        assert report['checks']['reported_model_id']==('failed' if mismatch else 'incomplete')
        assert report['checks']['configured_endpoint_conversation']=='failed'
        check_output(report,label)
    model.calls=[]
    model.queue=[response(EXPECTED,text) for text in rows]
    summary=readiness.assess(ALIAS,model.server_port,dispatch,expected_model=EXPECTED)
    assert KEY not in summary and summary['local_checks']=='passed'
    assert not model.queue and len(model.calls)==8


if __name__=='__main__':
    with patch('readiness.shutil.which',return_value='node'), HTTPServer(('127.0.0.1',0),Model) as server:
        protocol()
        server.status=200
        thread=Thread(target=server.serve_forever,kwargs={'poll_interval':.05})
        thread.start()
        try:
            trial_cases(server)
        finally:
            server.shutdown()
            thread.join()
    print('Passed private stage reports, malformed diagnostics, model switches and six failure positions.')
