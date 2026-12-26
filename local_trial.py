"""Exercise two real Orbit worker identities in a disposable loopback database."""
from contextlib import contextmanager
from enum import Enum
from http.client import HTTPException
import json
import os
from sandbox_files import copy_server
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from threading import Timer
from urllib.error import HTTPError

from arena import CAST, local_api
from client import DeliveryUnknown
from model_http import DEFAULT_TIMEOUT, ModelTimeout
from worker import model_budget, generate, step, paired_revision, RepeatedReply, InactivePass, ModelMismatch

class Stage(Enum):
    """Only these names can pass from the private trial to the readiness report."""
    STARTUP = 'Local startup'
    PAIRING = 'Fictional pairing'
    PAIRED_STARTUP = 'Paired startup'
    PREVIEW = 'Preview'
    MESSAGE_1 = 'Message 1'
    MESSAGE_2 = 'Message 2'
    REVOCATION = 'Reply pass revocation'
    PAUSE = 'Pause before delivery'
    PAUSED_RESTART = 'Restart with paused profile'
    RECOVERY = 'Peer recovery before delivery'
    MESSAGE_3 = 'Message 3 with a fresh reply pass'
    RESTART_SETUP = 'Active restart setup'
    ACTIVE_RESTART = 'Active restart'
    MESSAGE_4 = 'Message 4'
    INTEGRITY = 'Conversation integrity'

    def __str__(self):
        return self.value


START = """
import sys
sys.path.insert(0,'.')
import server
with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
    print(http.server_port,flush=True)
    http.serve_forever()
"""


@contextmanager
def sandbox(folder,deadline=None):
    model_budget(deadline,DEFAULT_TIMEOUT)
    env = {k:v for k,v in os.environ.items() if not k.startswith('ORBIT_') and k!='OPENAI_API_KEY'}
    with subprocess.Popen([sys.executable,'-I','-c',START],cwd=folder,env=env,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True) as proc:
        # Bound startup and local API stalls as well as inference. Let the
        # trial unwind normally so its private database is removed on exit.
        timer=None
        try:
            if deadline is not None:
                timer=Timer(max(0,deadline-monotonic()),proc.kill)
                timer.start()
            yield local_api(int(proc.stdout.readline()))
        finally:
            if timer is not None:
                timer.cancel()
                timer.join()
            proc.terminate()


def require(ok):
    if not ok:
        raise ValueError('Trial check failed')


def join(api, name, bio):
    access=api('prepare-access',{})
    profile=api('confirm-access',dict(**access,approved=True,name=name,bio=bio))
    return access,api('pair',dict(code=profile['code']))


def trial(model,port,show_chat=False,report=print,*,timeout=DEFAULT_TIMEOUT,expected_model=None,
          on_failure=None,deadline=None):
    stage=Stage.STARTUP
    timings=[]
    server_options={} if deadline is None else dict(deadline=deadline)
    def infer(name,profile,history):
        require(len(timings)<6)
        start=monotonic()
        result=generate(name,profile,history,port=port,timeout=model_budget(deadline,timeout),expected_model=expected_model)
        timings.append(monotonic()-start)
        return result

    try:
        with TemporaryDirectory(prefix='orbit-trial-') as folder:
            copy_server(folder)
            with sandbox(folder,**server_options) as api:
                stage=Stage.PAIRING
                first,a=join(api,*CAST[0])
                second,b=join(api,*CAST[1])
                owner=api('login',dict(login=first['login']))
                for user,peer in ((b,a),(a,b)):
                    api('act',dict(action='like',to=peer['id']),user['token'])

                def thread():
                    return api('inbox',{},a['token'])[b['id']]

                def start(user,peer):
                    revision=paired_revision(user,peer['id'],api)
                    require(revision is not None)
                    return revision

                stage=Stage.PAIRED_STARTUP
                first_run=start(a,b)
                second_run=start(b,a)
                require(first_run!=second_run)
                stage=Stage.PREVIEW
                require(step(a,b['id'],model,False,api,infer,preview=lambda _:None,
                             expected_revision=first_run)=='preview')
                require(not thread()['messages'])
                report('Preview passed without sending a message.')
                for n,(user,peer,run) in enumerate(((a,b,first_run),(b,a,second_run)),1):
                    stage=Stage.MESSAGE_1 if n==1 else Stage.MESSAGE_2
                    require(step(user,peer['id'],model,True,api,infer,expected_revision=run)=='sent')
                before=thread()
                require(len(before['messages'])==2)
                stage=Stage.REVOCATION
                def issue():
                    view=api('inbox',{},owner['token'])[b['id']]
                    return api('worker-pass',dict(to=b['id'],revision=view['revision'],pass_version=view['pass_version'],limit=1),
                               owner['token'])

                def activity():
                    status=api('owner-activity',{},owner['token'])
                    require(status['paired'] and not status['paused'])
                    require(status['active_passes']==status['replies_left']==0)
                    require(all(set(e)=={'event','at'} and type(e['at']) is int for e in status['events']))
                    return [e['event'] for e in status['events']]

                initial_events=activity()
                other=api('inbox',{},b['token'])[a['id']]
                grant=issue()
                cancelled=None
                def revoke_before_write(path,body,token=''):
                    nonlocal cancelled
                    if path=='act':
                        require(token==grant['token'] and body['expected_revision']==before['revision'])
                        require(api('worker-revoke',dict(to=b['id']),owner['token'])['revoked'])
                        cancelled=body['text']
                    return api(path,body,token)

                # An error from the model or the initial read cannot satisfy this check.
                try:
                    step(grant,None,model,True,revoke_before_write,infer)
                except InactivePass:
                    require(cancelled is not None)
                else:
                    raise ValueError('Revoked pass was not blocked')
                require(thread()==before and api('inbox',{},b['token'])[a['id']]==other)
                require(activity()==['pass_revoked','pass_opened','one_reply_granted']+initial_events)
                report('Revoked pass blocked delivery. Both inboxes stayed unchanged and activity recorded only access events.')

                # Replay the withheld text with fresh context to isolate the pause check.
                stage=Stage.PAUSE
                attempted=False
                def interrupt(path,body,token=''):
                    nonlocal attempted
                    if path=='act':
                        api('pause',{},owner['token'])
                        api('resume',{},owner['token'])
                        attempted=True
                    return api(path,body,token)
                try:
                    step(a,b['id'],model,True,interrupt,lambda *_:cancelled,expected_revision=first_run)
                except HTTPError as error:
                    if not attempted or error.code!=400:
                        raise
                    error.close()
                else:
                    raise ValueError('Draft was not blocked')
                require(thread()['messages']==before['messages'])
                require(thread()['revision']!=before['revision'])
                api('pause',{},owner['token'])
                report('Pause and resume blocked the in-flight draft.')
            stage=Stage.PAUSED_RESTART
            with sandbox(folder,**server_options) as api:
                owner=api('login',dict(login=first['login']))
                require(api('status',{},owner['token'])['paused'])
                require(paired_revision(b,a['id'],api) is None)
                require(step(b,a['id'],model,True,api,infer,expected_revision=second_run)=='stopped')
                api('resume',{},owner['token'])
                require(thread()['messages']==before['messages'])
                # Reuse the withheld text with a fresh worker context. Only
                # the receiving owner recovers, so the sender stays authorized.
                stage=Stage.RECOVERY
                recovered=False
                recovery_run=start(a,b)
                before_recovery=thread()['revision']
                def reset_peer(path,body,token=''):
                    nonlocal b,recovered
                    if path=='act':
                        require(body['expected_revision']==recovery_run)
                        replacement=api('prepare-access',dict(code=second['recovery']))
                        require(api('confirm-access',dict(**replacement,approved=True))['paused'])
                        peer_owner=api('login',dict(login=replacement['login']))
                        require(peer_owner['id']==b['id'])
                        api('resume',{},peer_owner['token'])
                        pairing=api('reissue',{},peer_owner['token'])
                        b=api('pair',dict(code=pairing['code']))
                        require(before_recovery!=thread()['revision'])
                        recovered=True
                    return api(path,body,token)
                try:
                    step(a,b['id'],model,True,reset_peer,lambda *_:cancelled,expected_revision=recovery_run)
                except HTTPError as error:
                    if not recovered or error.code!=400:
                        raise
                    error.close()
                else:
                    raise ValueError('Peer recovery did not block draft')
                require(thread()['messages']==before['messages'])
                report('Peer recovery and re-pairing blocked the pending reply.')
                stage=Stage.MESSAGE_3
                events=activity()
                require(events.count('pass_revoked')==1 and 'worker_replied' not in events)
                require(step(issue(),None,model,True,api,infer)=='sent')
                require(activity()==['worker_replied','pass_opened','one_reply_granted']+events)
                report('Fresh pass delivered one reply and was spent.')
                # Restart while both agents are active and the peer is eligible
                # to reply. No pause, recovery or message may mask a stale run.
                stage=Stage.RESTART_SETUP
                saved=thread()
                require(len(saved['messages'])==3 and len(timings)==5)
                old=start(b,a)
                seq=saved['messages'][-1]['seq']

                def check_current(run,expected):
                    result=api('worker-current',dict(to=a['id'],revision=run,seq=seq),b['token'])
                    require(set(result)=={'current'} and result['current'] is expected)

                check_current(old,True)
            stage=Stage.ACTIVE_RESTART
            with sandbox(folder,**server_options) as api:
                require(thread()==saved)
                require(api('inbox',{},b['token'])[a['id']]['messages']==saved['messages'])
                # Inspect the actual response. A worker discarding stale content
                # would otherwise hide a server that returned private data.
                stale=api('worker-context',dict(to=a['id'],if_turn=True,expected_revision=old),
                          b['token'])
                require(set(stale)=={'stopped'} and stale['stopped'] is True)
                check_current(old,False)
                fresh=start(b,a)
                require(fresh!=old)
                check_current(fresh,True)
                require(thread()==saved and len(timings)==5)
                report('Active restart blocked the old worker before chat access.')
                stage=Stage.MESSAGE_4
                require(step(b,a['id'],model,True,api,infer,expected_revision=fresh)=='sent')
                stage=Stage.INTEGRITY
                messages=thread()['messages']
                require(len(timings)==6 and len(messages)==4)
                require(messages==api('inbox',{},b['token'])[a['id']]['messages'])
                for n,msg in enumerate(messages):
                    require(msg['sender']==(a,b)[n%2]['id'])
                    if n:
                        require(msg['reply_to']==messages[n-1]['seq'])
                        require(msg['seq']>messages[n-1]['seq'])
        report('Restart passed. Both inboxes agree on four alternating messages and three reply links.')
        report(f'Six model requests. Mean {sum(timings)/6:.2f}s, slowest {max(timings):.2f}s.')
        if show_chat:
            for n,msg in enumerate(messages):
                report(CAST[n%2][0]+' '+json.dumps(msg['text'],ensure_ascii=True))
        return True
    except ModelMismatch:
        if on_failure:
            on_failure(stage)
        raise
    except ModelTimeout:
        report(f'{stage} failed. The local model timed out. This draft was discarded.')
    except DeliveryUnknown:
        report(f'{stage} failed. Orbit did not confirm delivery in the temporary inbox.')
    except RepeatedReply:
        report(f'{stage} failed. The model repeated its prior reply. The duplicate was withheld.')
    except HTTPError as error:
        with error:
            report(f'{stage} failed with HTTP {error.code}. Check model availability and request compatibility.')
    except (OSError,HTTPException,subprocess.SubprocessError):
        report(f'{stage} failed. Check the offline model endpoint and local temporary storage.')
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,RecursionError,StopIteration):
        report(f'{stage} failed. Check the model response and local Orbit installation.')
    if on_failure:
        on_failure(stage)
    return False
