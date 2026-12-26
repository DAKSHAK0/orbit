"""Use disposable loopback checks to verify a single end-to-end model budget."""
from contextlib import redirect_stderr, redirect_stdout
from http.server import ThreadingHTTPServer
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
from unittest.mock import patch

import local_trial
import readiness
from test_local_check import ProbeFixture
from test_trial_restart import ANSWERS


class SlowModel(ProbeFixture):
    def do_POST(self):
        server=self.server
        if len(server.calls)==server.block:
            self.rfile.read(int(self.headers['Content-Length']))
            server.calls.append((self.path,self.headers.get('Authorization'),None))
            # Read until Orbit closes its socket, without sleeping through
            # an inflated timeout or sending even a partial reply.
            self.connection.settimeout(8)
            if self.connection.recv(1)==b'':
                server.disconnected.set()
            return
        super().do_POST()


def run_case(server,block,budget,request_timeout=6):
    server.disconnected=Event()
    server.calls=[]
    server.block=block
    server.answers=['Fictional opening','{"action":"wait"}','moon','fern','sketch',*ANSWERS]
    calls=[]
    def run(script,*args):
        if script!='check_local.py':
            return 0
        calls.append(args)
        return readiness.execute(script,*args)

    start=monotonic()
    report=readiness.assess('simulated-only',server.server_port,run,challenge=True,
                            model_budget=budget,timeout=request_timeout)
    elapsed=monotonic()-start
    assert len({args[args.index('--validation-deadline')+1] for args in calls})==1
    assert all(auth is None for _,auth,_ in server.calls)
    assert all(secret not in json.dumps(report) for secret in ['Fictional opening','simulated-only',*ANSWERS])
    assert report['model_budget_seconds']==budget
    if block is None:
        assert len(server.calls)==11 and len(calls)==3 and report['local_checks']=='passed',report
        assert 'model_budget_exhausted_at' not in report
        return
    assert report['local_checks']=='failed' and len(server.calls)==block+1,report
    assert server.disconnected.wait(1)
    if request_timeout<budget:
        assert 'model_budget_exhausted_at' not in report
        assert report['protocol_failure_reason']=='Local model timed out'
        assert elapsed<budget
        return
    assert budget-0.05<=elapsed<budget+2,elapsed
    phase=report['model_budget_exhausted_at']
    assert phase=={1:'protocol',3:'challenge',6:'conversation'}[block]
    phases=['protocol','challenge','conversation']
    assert len(calls)==phases.index(phase)+1
    assert [report['checks']['configured_endpoint_'+p] for p in phases]==(
        ['passed']*(len(calls)-1)+['failed']+['skipped']*(3-len(calls)))
    if phase=='protocol':
        assert report['protocol_failure_stage']=='Arena decision'
    if phase=='challenge':
        assert report['challenge_failure_stage']=='Untrusted chat'
    if phase=='conversation':
        assert report['conversation_failure_stage']=='Message 1'
    out=io.StringIO()
    with patch.object(readiness,'assess',return_value=report),redirect_stdout(out):
        assert readiness.main(['--model','fiction','--model-budget',str(budget)])==1
    assert 'Overall model time limit reached during '+phase in out.getvalue()


def boundary_checks():
    # Exercise the real option parser without recursively launching verify.py.
    for args in ([],['--model','fiction']):
        for value in (['2'] if not args else ['-1','0','nan','inf','6601']):
            with patch.object(readiness,'assess') as assess,redirect_stderr(io.StringIO()):
                try:
                    readiness.main([*args,'--model-budget',value])
                except SystemExit as exc:
                    assert exc.code==2 and not assess.called
                else:
                    raise AssertionError('Invalid budget accepted')
    # Simulate expiry just between phases. No new child may be launched.
    calls=[]
    def run(script,*args):
        if script=='check_local.py':
            calls.append(args[0])
        return 0
    with patch.object(readiness,'monotonic',side_effect=[10,10,10.8,11]):
        report=readiness.assess('fiction',runner=run,challenge=True,model_budget=1,expected_model='test')
    assert calls==['--json']
    assert report['model_budget_exhausted_at']=='challenge'
    assert report['checks']['reported_model_id']=='incomplete'
    assert report['checks']['configured_endpoint_conversation']=='skipped'
    # A late success must never turn into a pass.
    with patch.object(readiness,'monotonic',side_effect=[10,10,11.1]):
        report=readiness.assess('fiction',runner=run,model_budget=1)
    assert report['local_checks']=='failed' and report['model_budget_exhausted_at']=='protocol'
    # CLI budgets survive argument parsing. Only the final report is public.
    out=io.StringIO()
    with patch.object(readiness,'assess',return_value=report) as assess, redirect_stdout(out):
        assert readiness.main(['--model','fiction','--model-budget','1','--json'])==1
    assert assess.call_args.kwargs['model_budget']==1 and json.loads(out.getvalue())==report
    # Child cleanup cannot turn a timed-out validation into an indefinite wait.
    with patch.object(readiness,'monotonic',return_value=10),patch.object(readiness.subprocess,'run') as proc:
        proc.side_effect=readiness.subprocess.TimeoutExpired('fiction',3,output=b'untrusted text')
        assert readiness.execute('check_local.py','--json','--validation-deadline','11')==1
        assert proc.call_args.kwargs['timeout']==3
        proc.reset_mock()
        assert readiness.execute('check_local.py','--json','--validation-deadline','10')==1
        proc.assert_not_called()
    # No startup announcement. Ensure the disposable process is reaped.
    with TemporaryDirectory() as root,patch.object(local_trial,'START','import time; time.sleep(12)'):
        start=monotonic()
        try:
            with local_trial.sandbox(Path(root),deadline=start+0.3):
                raise AssertionError('Unexpected startup')
        except (ValueError,local_trial.ModelTimeout):
            pass
        assert monotonic()-start<2


if __name__=='__main__':
    boundary_checks()
    with patch.object(readiness.shutil,'which',return_value='node'), ThreadingHTTPServer(('127.0.0.1',0),SlowModel) as server:
        server.status=200
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            run_case(server,1,1.5)
            run_case(server,3,2)
            run_case(server,6,3)
            run_case(server,0,5,0.25)
            run_case(server,None,20)
        finally:
            server.shutdown()
            thread.join()
    print('Passed shared model budget across three phases, per-request timeout, startup cleanup and 11 fictional requests.')
