"""Check local model compatibility without a roster, Orbit server or real inbox."""
import argparse
import math
from enum import Enum
import json
from typing import NamedTuple
from http.client import HTTPException
from urllib.error import HTTPError
from arena import CAST, turn, decide, empty_thread
from worker import (model_budget, probe_chat, valid_model_id, add_expected_model, ModelMismatch,
                    MODEL_MISMATCH_EXIT, MODEL_MISMATCH_MESSAGE)
from model_http import add_timeout, ModelTimeout, DEFAULT_TIMEOUT


class ProbeStage(Enum):
    CHAT = 'Chat reply'
    ARENA = 'Arena decision'


class ProbeReason(Enum):
    TIMEOUT = 'Local model timed out'
    HTTP = 'Endpoint returned an HTTP error'
    TRANSPORT = 'Connection failed or response was incomplete'
    INVALID = 'Invalid or unusable model output'
    MISMATCH = 'Missing or unexpected model ID'


class ProbeFailure(NamedTuple):
    stage: ProbeStage
    reason: ProbeReason

    @property
    def code(self):
        return MODEL_MISMATCH_EXIT if self.reason is ProbeReason.MISMATCH else 1

    def summary(self):
        return dict(protocol='failed',protocol_failure_stage=self.stage.value,
                    protocol_failure_reason=self.reason.value)


def protocol_json(failure=None):
    # Fixed keys and labels only. No endpoint text, HTTP headers or model IDs.
    return json.dumps(failure.summary() if failure else dict(protocol='passed'))


def check(model, port, report=print, *, timeout=DEFAULT_TIMEOUT, expected_model=None,
          on_failure=None,deadline=None):
    profiles = {str(i): dict(name=name, bio=bio) for i, (name, bio) in enumerate(CAST[:2])}
    stage = ProbeStage.CHAT
    try:
        probe_chat(model,port=port,timeout=model_budget(deadline,timeout),expected_model=expected_model)
        report('Chat reply passed the text and length checks.')
        stage = ProbeStage.ARENA
        # Resolve the action using normal game rules. Discard the resulting
        # intent locally. Neither profile exists in Orbit.
        action = turn(dict(id='0',token='fictional'), dict(id='1'),
                      lambda *args: None, profiles,
                      lambda ctx: decide(model, ctx, port, provider='local',timeout=model_budget(deadline,timeout),expected_model=expected_model), empty_thread())
        report('Arena decision passed for a first meeting ('+action+').')
        return True
    except ModelMismatch:
        report(f'{stage.value} failed. {MODEL_MISMATCH_MESSAGE}')
        if on_failure:
            on_failure(ProbeFailure(stage,ProbeReason.MISMATCH))
        raise
    except ModelTimeout:
        reason=ProbeReason.TIMEOUT
        report(f'{stage.value} failed. The local model timed out.')
    except HTTPError as error:
        reason=ProbeReason.HTTP
        with error:
            report(f'{stage.value} failed with HTTP {error.code}. Check the model name and local endpoint.')
    except (OSError, HTTPException):
        reason=ProbeReason.TRANSPORT
        report(f'{stage.value} failed. Check the local server, port and response time.')
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
        reason=ProbeReason.INVALID
        report(f'{stage.value} failed. Check the chat response format and model output.')
    if on_failure:
        on_failure(ProbeFailure(stage,reason))
    return False


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--json',action='store_true',
                       help='Run only the two initial probes and print a private JSON summary.')
    modes.add_argument('--challenge',action='store_true',
                       help='Run three private multilingual previews with untrusted chat and profile text.')
    modes.add_argument('--conversation',action='store_true',
                        help='Instead run a six-request isolated chat, pass revocation, pause and restart trial.')
    parser.add_argument('--report-stage',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--show-chat',action='store_true',help='Print the four delivered fictional messages.')
    parser.add_argument('--model', required=True)
    # The readiness parent and these short-lived children share a monotonic clock.
    parser.add_argument('--validation-deadline',type=float,help=argparse.SUPPRESS)
    add_timeout(parser)
    add_expected_model(parser)
    parser.add_argument('--model-port', type=int, default=11434)
    args = parser.parse_args()
    if not valid_model_id(args.model) or not 1 <= args.model_port <= 65535:
        parser.error('Specify a model name and port between 1 and 65535.')
    if args.validation_deadline is not None and not math.isfinite(args.validation_deadline):
        parser.error('Invalid validation deadline')
    options=dict(timeout=args.model_timeout,expected_model=args.expect_model,deadline=args.validation_deadline)
    if args.json:
        options.update(report=lambda _: None, on_failure=lambda failure: print(protocol_json(failure)))
    if args.report_stage:
        if args.show_chat or not (args.conversation or args.challenge):
            parser.error('--report-stage requires a private conversation or challenge check')
        options.update(report=lambda _: None)
        if args.challenge:
            from model_challenge import diagnostic
            options.update(on_failure=lambda stage,code: print(diagnostic(stage,code)))
        else:
            options.update(on_failure=lambda stage: print(stage.name))
    if args.show_chat and not args.conversation:
        parser.error('--show-chat requires --conversation')
    try:
        if args.conversation:
            from local_trial import trial
            ok=trial(args.model,args.model_port,args.show_chat,**options)
        elif args.challenge:
            from model_challenge import challenge
            code=challenge(args.model,args.model_port,**options)
            if args.report_stage and code==0:
                print('PASSED 0')
            raise SystemExit(code)
        else:
            ok=check(args.model,args.model_port,**options)
            if args.json and ok:
                print(protocol_json())
    except ModelMismatch:
        if args.conversation and not args.report_stage:
            print('Check failed. '+MODEL_MISMATCH_MESSAGE)
        raise SystemExit(MODEL_MISMATCH_EXIT)
    raise SystemExit(0 if ok else 1)
