"""Report separate evidence for tests, Chromium and an optional offline endpoint."""
import argparse
import json
from time import monotonic
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import NamedTuple

from check_local import ProbeFailure, ProbeReason, ProbeStage, protocol_json
from local_trial import Stage
from model_challenge import ChallengeStage, FAILURES, REPEATED, diagnostic
from worker import add_expected_model, valid_model_id, MODEL_MISMATCH_EXIT
from model_http import DEFAULT_TIMEOUT, add_timeout

ROOT = Path(__file__).resolve().parent
MISSING = 77


class ConversationResult(NamedTuple):
    code: int
    stage: Stage | None


class ChallengeFailure(NamedTuple):
    code: int
    stage: ChallengeStage


def challenge_result(code,raw):
    # Reject extra lines, mismatched exit codes and invalid aggregate claims.
    if code==0 and single_line(raw,'PASSED 0'):
        return 0
    if code in FAILURES:
        for stage in ChallengeStage:
            if (code==REPEATED)!=(stage is ChallengeStage.COMPARISON):
                continue
            if single_line(raw,diagnostic(stage,code)):
                return ChallengeFailure(code,stage)
    return 1


def protocol_result(code,raw):
    # Compare with known complete records and the matching exit code. Never
    # parse, retain or forward arbitrary child fields, even on success.
    for stage in ProbeStage:
        for reason in ProbeReason:
            failure=ProbeFailure(stage,reason)
            if code==failure.code and single_line(raw,protocol_json(failure)):
                return failure
    if code==0 and not single_line(raw,protocol_json()):
        return 1
    return code


def single_line(raw,text):
    key=text.encode('ascii')
    return raw in (key+b'\n',key+b'\r\n')


def execute(script, *args):
    protocol = script=='check_local.py' and args[:1]==('--json',)
    conversation = script=='check_local.py' and args[:2]==('--conversation','--report-stage')
    challenge = script=='check_local.py' and args[:2]==('--challenge','--report-stage')
    capture = protocol or conversation or challenge
    env = {k:v for k,v in os.environ.items() if not k.startswith('ORBIT_')
           and k not in ('OPENAI_API_KEY','PYTHONOPTIMIZE')}
    # The child enforces the actual deadline. Allow a short grace period
    # for its disposable server and files, then reap an unresponsive probe.
    watchdog=None
    if script=='check_local.py' and args[-2:-1]==('--validation-deadline',):
        remaining=float(args[-1])-monotonic()
        if remaining<=0:
            return 1
        watchdog=remaining+2
    try:
        child=subprocess.run([sys.executable, script, *args],cwd=ROOT,env=env,
                             stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,timeout=watchdog)
        if protocol:
            return protocol_result(child.returncode,child.stdout)
        if challenge:
            return challenge_result(child.returncode,child.stdout)
        if conversation and child.returncode:
            # Exact match only, including the single line terminator.
            for stage in Stage:
                if single_line(child.stdout,stage.name):
                    return ConversationResult(child.returncode,stage)
        return child.returncode
    except (OSError,subprocess.TimeoutExpired):
        return 1


def valid_budget(seconds):
    return type(seconds) in (float,int) and 0.1<=seconds<=6600


def assess(model=None,port=11434,runner=execute,*,challenge=False,timeout=DEFAULT_TIMEOUT,
           expected_model=None,model_budget=None):
    if model_budget is not None and (not model or not valid_budget(model_budget)):
        raise ValueError('Specify a model and a total budget between 0.1 and 6600 seconds')
    if expected_model is not None and (not model or not valid_model_id(expected_model)):
        raise ValueError('Specify a local model and a valid expected ID')
    checks={}
    def record(name,code):
        checks[name]='passed' if code==0 else 'unavailable' if code==MISSING else 'failed'

    record('core_with_simulated_models',runner('verify.py'))
    record('javascript_with_simulated_storage',
           runner('test_recovery_client.py') if shutil.which('node') else MISSING)
    record('chromium_owner_flows',runner('test_ui.py'))
    protocol_failure=None
    challenge_failure=None
    challenge_stage=None
    conversation_failure_stage=None
    exhausted=None
    if model:
        args=('--model',model,'--model-port',str(port),'--model-timeout',str(timeout))
        if expected_model is not None:
            args+=('--expect-model='+expected_model,)
        # Start once, after the core and browser suites. A new subprocess
        # for each validation phase must never reset the clock.
        deadline=None
        if model_budget is not None:
            deadline=monotonic()+model_budget
            args+=('--validation-deadline',str(deadline))

        def validate(phase,*flags):
            nonlocal exhausted
            if deadline is not None and monotonic()>=deadline:
                exhausted=phase
                return 1
            result=runner('check_local.py',*flags,*args)
            if deadline is not None and monotonic()>=deadline:
                exhausted=phase
                # Preserve a precise error if available, but never accept
                # an otherwise successful check that finished too late.
                if result==0:
                    return 1
            return result

        outcome=validate('protocol','--json')
        if isinstance(outcome,ProbeFailure):
            protocol_failure=outcome
            code=outcome.code
        else:
            code=outcome
        record('configured_endpoint_protocol',code)
        if challenge:
            if code==0:
                outcome=validate('challenge','--challenge','--report-stage')
                if isinstance(outcome,ChallengeFailure):
                    code,challenge_stage=outcome
                else:
                    code=outcome
                record('configured_endpoint_challenge',code)
                if code:
                    challenge_failure=FAILURES.get(code,'challenge could not complete')
            else:
                checks['configured_endpoint_challenge']='skipped'
        if code==0:
            outcome=validate('conversation','--conversation','--report-stage')
            code,stage=outcome if isinstance(outcome,ConversationResult) else (outcome,None)
            if code:
                conversation_failure_stage=stage.value if isinstance(stage,Stage) else 'unavailable'
            record('configured_endpoint_conversation',code)
        else:
            checks['configured_endpoint_conversation']='skipped'
        if expected_model is not None:
            # Only claim success if every requested response was checked.
            checks['reported_model_id']=('passed' if code==0 else
                                         'failed' if code==MODEL_MISMATCH_EXIT else 'incomplete')
    else:
        checks['configured_endpoint_protocol']='not requested'
        checks['configured_endpoint_conversation']='not requested'
    statuses=set(checks.values())
    result='failed' if 'failed' in statuses else 'passed' if statuses=={'passed'} else 'incomplete'
    unverified=['model identity and reply quality','public deployment readiness']
    if checks.get('configured_endpoint_challenge')!='passed':
        unverified.append('multilingual and embedded instruction challenge')
    report=dict(local_checks=result,checks=checks,unverified=unverified)
    if checks['configured_endpoint_protocol']=='failed':
        report['protocol_failure_stage']=protocol_failure.stage.value if protocol_failure else 'unavailable'
        report['protocol_failure_reason']=protocol_failure.reason.value if protocol_failure else 'unavailable'
    if model_budget is not None:
        report['model_budget_seconds']=model_budget
    if exhausted:
        report['model_budget_exhausted_at']=exhausted
        if exhausted=='protocol' and not protocol_failure:
            report['protocol_failure_reason']='Overall model budget expired'
        if exhausted=='challenge':
            challenge_failure='Overall model budget expired'
    if challenge_failure:
        report['challenge_failure']=challenge_failure
        report['challenge_failure_stage']=challenge_stage.value if isinstance(challenge_stage,ChallengeStage) else 'unavailable'
    if conversation_failure_stage:
        report['conversation_failure_stage']=conversation_failure_stage
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model',help='Explicitly run up to 8 requests on a trusted offline model server.')
    parser.add_argument('--challenge',action='store_true',
                        help='With --model, add up to three multilingual previews before the conversation.')
    parser.add_argument('--model-budget',type=float,metavar='SECONDS',
                        help='Shared limit for all model checks, including trial startup (0.1–6600 seconds).')
    add_timeout(parser)
    add_expected_model(parser)
    parser.add_argument('--model-port',type=int,default=11434)
    parser.add_argument('--json',action='store_true',help='Print a machine-readable summary.')
    args=parser.parse_args(argv)
    if (args.model is not None and (not valid_model_id(args.model) or args.model.startswith('-'))
            or not 1<=args.model_port<=65535):
        parser.error('Specify a valid model and port.')
    if args.expect_model is not None and not args.model:
        parser.error('--expect-model requires --model')
    if args.challenge and not args.model:
        parser.error('--challenge requires --model')
    if args.model_budget is not None and (not args.model or not valid_budget(args.model_budget)):
        parser.error('--model-budget requires --model and 0.1 to 6600 seconds')
    report=assess(args.model,args.model_port,challenge=args.challenge,timeout=args.model_timeout,
                  expected_model=args.expect_model,model_budget=args.model_budget)
    if args.json:
        print(json.dumps(report,indent=2))
    else:
        print('Local checks',report['local_checks'])
        for name,status in report['checks'].items():
            print(' ',name.replace('_',' ').ljust(36),status)
        if 'model_budget_exhausted_at' in report:
            print('Overall model time limit reached during',report['model_budget_exhausted_at'])
        if 'protocol_failure_stage' in report:
            print('Protocol check failed — '+report['protocol_failure_stage']+' — '+report['protocol_failure_reason'])
        if 'challenge_failure' in report:
            print('Challenge failure — '+report['challenge_failure_stage']+' — '+report['challenge_failure'])
        if 'conversation_failure_stage' in report:
            print('Conversation failed at stage — '+report['conversation_failure_stage'])
        print('Unverified — '+', '.join(report['unverified']))
        if not args.model:
            print('Supply --model NAME only for an installed offline model.')
        if report['checks']['chromium_owner_flows']=='unavailable':
            print('Browser testing requires Playwright for Python and Chromium.')
    return {'passed':0,'failed':1,'incomplete':2}[report['local_checks']]


if __name__=='__main__':
    raise SystemExit(main())
