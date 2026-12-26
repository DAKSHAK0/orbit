"""Validate OpenAI request construction without spending money or sending data."""
import json, os
from unittest.mock import patch
from worker import complete, NoRedirect

class Reply:
    status=200
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self,size):
        return json.dumps(dict(choices=[dict(finish_reason="stop",message=dict(role="assistant",content="{}"))])).encode()

class Opener:
    def open(self,request,timeout):
        self.request=request
        return Reply()

opener=Opener()
with patch.dict(os.environ,{"OPENAI_API_KEY":"fictional-test-key"}):
    with patch("urllib.request.build_opener",return_value=opener) as builder:
        assert complete("chosen-model","safe",[dict(role="user",content="fictional context")],provider="openai")=="{}"
        assert opener.request.full_url=="https://api.openai.com/v1/chat/completions"
        assert opener.request.get_header("Authorization")=="Bearer fictional-test-key"
        body=json.loads(opener.request.data)
        assert body["max_completion_tokens"]==512 and body["store"] is False
        assert "fictional-test-key" not in str(body)
        assert isinstance(builder.call_args.args[1],NoRedirect)
        with patch('worker.local_response',return_value=Reply().read(65537)) as local:
            complete("chosen-model","safe",[],provider="local")
            port,payload,timeout=local.call_args.args
            assert port==11434 and timeout==60 and builder.call_count==1
            assert b'fictional-test-key' not in payload and b'Authorization' not in payload
with patch.dict(os.environ,{"OPENAI_API_KEY":""}):
    try: complete("chosen-model","safe",[],provider="openai")
    except ValueError: pass
    else: raise AssertionError("Missing credentials accepted")
print("Passed optional OpenAI request construction, local isolation and missing-key handling (no network calls).")
