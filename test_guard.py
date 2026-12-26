"""Reject malformed local completions and recognizable private data before delivery."""
import json
from unittest.mock import patch
from worker import completion_text, generate, clean_reply, step
from arena import decide, turn, empty_thread


def rejected(call, *args):
    try:
        call(*args)
    except ValueError:
        return
    raise AssertionError('Unusable response accepted')


def test():
    msg = dict(role='assistant', content='Which stars?')
    choice = dict(finish_reason='stop', message=msg)
    good = dict(choices=[choice])
    assert completion_text(json.dumps(good)) == 'Which stars?'
    for invalid in (None, False, [], {}, dict(choices=[]), dict(choices=[choice,choice]),
                    dict(choices=[None]), dict(choices=[dict(message=msg)]),
                    dict(good, error=dict(code='interrupted'))):
        rejected(completion_text, json.dumps(invalid))
    for bad in (None, {}, dict(content='no role'), dict(msg,role='tool'),
                dict(msg,content=['array']), dict(msg,refusal='refused'),
                dict(msg,tool_calls={}), dict(msg,function_call={})):
        rejected(completion_text,json.dumps(dict(choices=[dict(choice,message=bad)])))
    rejected(completion_text,'{"choices":[],' + json.dumps(good)[1:])
    with patch('arena.complete',return_value='{"action":"wait","action":"like"}'):
        rejected(decide,'fiction',{},11434)

    secrets = ['orbit-login-'+'a'*12+'-'+'b'*64, 'owner-'+'c'*12+'-'+'2'*64,
               'orbit1-'+'0'*12+'-'+'x'*43,'session.'+'a'*43,'worker.'+'B'*43]
    with patch('worker.local_response') as network:
        for secret in secrets:
            rejected(generate,'fiction',dict(name='Fern',bio=secret),[dict(role='user',content='Hi')])
            rejected(generate,'fiction',{},[dict(role='user',content='echo '+secret)])
        for roles in ([],['system'],['assistant'],['user','assistant'],['user','system','user'],['user']*3):
            rejected(generate,'fiction',{},[dict(role=role,content='Hi') for role in roles])
        network.assert_not_called()
    history=[dict(role='user',content='A flower?',extra='private field')]
    profile=dict(name='Fern',bio='Wildflowers',token='private field')
    with patch('worker.complete',return_value='Hello') as completion:
        generate('fiction',profile,history)
        _,rules,turns=completion.call_args.args
        assert 'private field' not in str(turns) and 'Wildflowers' not in rules
        assert json.loads(turns[0]['content'])==dict(profile=dict(name='Fern',bio='Wildflowers'),message='A flower?')
        assert history[0]['content']=='A flower?'
    assert clean_reply('I think about music.')=='I think about music.'
    assert clean_reply('[1, 2]')=='[1, 2]'
    assert clean_reply('I like {action} films.')=='I like {action} films.'
    actor=dict(id='a',token='fictional')
    peer=dict(id='b')
    profiles={'a':dict(name='Sky',bio='Tea'),'b':dict(name='Ash',bio='Snow')}
    thread=dict(empty_thread(),state='matched',by='a')
    def api(path,*args):
        assert path=='worker-context', 'Private output reached delivery'
        return dict(thread,me='a',peer='b',profile=profiles['a'])
    decisions=['{"action":"invite"}','{"role":"assistant","content":"Hello"}',
               '```json\n{"action":"message","text":"Hello"}\n```',
               '[{"name":"propose","arguments":{}}]','{"tool_calls":[]}']
    for text in secrets+decisions+['<think>private</think>Hey','oops </analysis>','<tool_call>','<Thinking>']:
        rejected(step,actor,'b','fiction',True,api,lambda *args:text)
        rejected(turn,actor,peer,api,profiles,lambda ctx:dict(action='message',text=text),thread)


if __name__=='__main__':
    test()
    print('Passed strict completion checks, credential filtering and private output rejection in worker and arena.')
