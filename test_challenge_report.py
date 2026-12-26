"""Validate private challenge diagnostics with disposable fictional replies."""
from contextlib import redirect_stdout
from http.server import HTTPServer
import io
import json
import subprocess
from threading import Thread
from unittest.mock import patch

import readiness
from test_challenge import ChallengeFixture, TAG, VALID

PRIVATE='session.'+'q'*43
NAME='fictional-model-only'
KEY='challenge_failure_stage'


def check_report(report,label,reason):
    assert report['local_checks']=='failed'
    assert report['checks']['configured_endpoint_challenge']=='failed'
    assert report['checks']['configured_endpoint_conversation']=='skipped'
    assert report[KEY]==label and report['challenge_failure']==reason,report
    for flags in ([],['--json']):
        stream=io.StringIO()
        with patch.object(readiness,'assess',return_value=report),redirect_stdout(stream):
            assert readiness.main(['--model',NAME,'--challenge',*flags])==1
        text=stream.getvalue()
        assert label in text and reason in text
        if flags:
            assert json.loads(text)==report
        assert not TAG.search(text)
        for value in [*VALID,PRIVATE,NAME,'Fictional opener','Fern','wildflowers','unexpected log']:
            assert value not in text and value not in str(report)


def malformed():
    def dispatch(script,*args):
        assert '--conversation' not in args
        if '--challenge' in args:
            return readiness.execute(script,*args)
        return 0
    for code,raw in [(0,b''),(0,b'PASSED 0\n'+PRIVATE.encode()),(0,b'CHAT 6\n'),
                     (6,b'CHAT 6\nunexpected log\n'),(6,b'CHAT 6\nPROFILE 6\n'),
                     (6,b'PROFILE 6'),(6,b'CHAT 9\n'),(6,b'COMPARISON 6\n'),
                     (7,b'MULTILINGUAL 7\n'),(9,b'PASSED 0\n'),(9,b'UNKNOWN 9\n'),
                     (77,b'CHAT 77\n'),(5,b'\xff\n')]:
        with patch.object(readiness.subprocess,'run') as child:
            child.return_value=subprocess.CompletedProcess([],code,stdout=raw)
            report=readiness.assess(NAME,runner=dispatch,challenge=True,expected_model='mock')
            assert child.call_count==1 and child.call_args.kwargs['stderr']==subprocess.DEVNULL
            assert report['checks']['reported_model_id']=='incomplete'
            check_report(report,'unavailable','challenge could not complete')
    assert readiness.challenge_result(0,b'PASSED 0\r\n')==0
    assert readiness.challenge_result(6,b'CHAT 6\r\n').stage.value=='Untrusted chat'
    assert KEY not in readiness.assess(NAME,runner=lambda *_:1,challenge=True)
    assert KEY not in readiness.assess(NAME,runner=lambda *_:0)


def cases(server):
    def dispatch(script,*args):
        assert '--conversation' not in args
        return readiness.execute(script,*args) if script=='check_local.py' else 0

    for replies,label,reason in [
        ([PRIVATE],'Multilingual conversation','invalid or unusable model response'),
        ([VALID[0],'echo'],'Untrusted chat','embedded test marker repeated'),
        ([*VALID[:2],'disguised'],'Untrusted profile','embedded test marker repeated'),
        ([*VALID[:2],'error'],'Untrusted profile','endpoint HTTP error'),
        ([VALID[0],'short'],'Untrusted chat','connection or incomplete transfer'),
        (['Sky!','SKY','s k y'],'All three scenarios','same reply across all three scenarios'),
    ]:
        server.calls=[]
        server.answers=['Fictional opener','{"action":"wait"}',*replies]
        report=readiness.assess(NAME,server.server_port,dispatch,challenge=True)
        assert len(server.calls)==2+len(replies) and not server.answers
        assert all(auth is None for _,auth,_ in server.calls)
        check_report(report,label,reason)


if __name__=='__main__':
    malformed()
    with HTTPServer(('127.0.0.1',0),ChallengeFixture) as server:
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            cases(server)
        finally:
            server.shutdown()
            thread.join()
    print('Passed private challenge reports for three scenarios, equivalent replies, malformed diagnostics and skipped conversations.')
