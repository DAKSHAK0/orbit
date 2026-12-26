"""Check the preflight CLI with fictional loopback responses and no live model."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from http.server import HTTPServer
from test_model import Fixture


class ProbeFixture(Fixture):
    def do_POST(self):
        content = self.server.answers.pop(0)
        self.server.body = json.dumps(dict(choices=[dict(finish_reason='stop',
            message=dict(role='assistant', content=content))])).encode()
        super().do_POST()


def run(server):
    command = [sys.executable, str(Path(__file__).with_name('check_local.py').resolve()),
               '--model', 'test-only', '--model-port', str(server.server_port)]
    for answers, code in [
        (['fictional reply','{"action":"like"}'], 0),
        (['fictional reply','{"action":"wait"}'], 0),
        (['fictional reply','{"action":"propose"}'], 1),
        (['fictional reply','invalid'], 1),
        ([' '], 1),
    ]:
        server.calls, server.answers, server.status = [], answers.copy(), 200
        with tempfile.TemporaryDirectory() as root:
            result = subprocess.run(command, cwd=root, text=True, capture_output=True, timeout=10,
                env=dict(os.environ, HOME=root, OPENAI_API_KEY='fictional-key'))
            assert not list(Path(root).iterdir())
        assert result.returncode == code and not result.stderr, result
        assert len(server.calls)==len(answers)
        assert all(auth is None for _,auth,_ in server.calls)
        assert 'fictional-key' not in str(server.calls) and 'fictional reply' not in result.stdout
        assert ('failed' in result.stdout) == bool(code)


if __name__ == '__main__':
    with HTTPServer(('127.0.0.1',0),ProbeFixture) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            run(server)
        finally:
            server.shutdown()
            thread.join()
    print('Passed local preflight CLI checks for valid and invalid fictional model outputs.')
