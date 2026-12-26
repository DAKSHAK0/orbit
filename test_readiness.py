"""Verify report semantics and drive the optional path with a loopback fixture."""
from contextlib import redirect_stdout
from http.server import HTTPServer
import io
import json
import os
from threading import Thread
from unittest.mock import patch
import readiness
from test_local_check import ProbeFixture


def run():
    calls=[]
    def fixture(script,*args):
        calls.append((script,*args))
        return 0
    with patch('readiness.shutil.which',return_value='node'):
        report=readiness.assess(runner=fixture)
        assert report['local_checks']=='incomplete'
        assert not any(call[0]=='check_local.py' for call in calls)
        assert report['checks']['configured_endpoint_protocol']=='not requested'
        assert readiness.assess('fake',runner=fixture)['local_checks']=='passed'
        def broken(script,*args):
            return 77 if script=='test_ui.py' else 1 if script=='check_local.py' else 0
        report=readiness.assess('fake',runner=broken,challenge=True)
        assert report['checks']['configured_endpoint_challenge']=='skipped'
        assert report['local_checks']=='failed'
        assert report['checks']['chromium_owner_flows']=='unavailable'
        assert report['checks']['configured_endpoint_conversation']=='skipped'
    with patch('readiness.shutil.which',return_value=None):
        assert readiness.assess('fake',runner=fixture)['local_checks']=='incomplete'
    with patch.dict(os.environ,{'OPENAI_API_KEY':'fiction','ORBIT_DB':'unused','PYTHONOPTIMIZE':'1'}):
        with patch('readiness.subprocess.run') as child:
            readiness.execute('verify.py')
            assert not {'OPENAI_API_KEY','ORBIT_DB','PYTHONOPTIMIZE'} & child.call_args.kwargs['env'].keys()
    # Exercise the actual two CLI commands. Stub only the surrounding checks
    # to avoid calling verify.py recursively from this test.
    with HTTPServer(('127.0.0.1',0),ProbeFixture) as server:
        server.answers=['Private reply','{"action":"wait"}','Preview','Comets?',
                        'I prefer stars.','Discard me.','Any favorites?','Polaris.']
        server.calls=[]
        server.status=200
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            def dispatch(script,*args):
                if script=='check_local.py':
                    return readiness.execute(script,*args)
                return 77 if script=='test_ui.py' else 0
            summary=readiness.assess('fixture-only',server.server_port,dispatch)
            assert summary['local_checks']=='incomplete'
            assert summary['checks']['configured_endpoint_conversation']=='passed'
            assert not server.answers and len(server.calls)==8
            assert all(auth is None for _,auth,_ in server.calls)
            out=io.StringIO()
            with patch('readiness.assess',return_value=summary),redirect_stdout(out):
                assert readiness.main(['--json'])==2
            assert json.loads(out.getvalue())==summary
            assert all(x not in out.getvalue() for x in ('Private reply','fixture-only','Polaris'))
        finally:
            server.shutdown()
            thread.join()


if __name__=='__main__':
    run()
    print('Passed readiness reporting, missing integrations, fixture isolation and eight simulated model requests.')
