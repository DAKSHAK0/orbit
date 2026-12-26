"""Exercise both sides of an owner pause using temporary local data."""
from sandbox_files import copy_server
from tempfile import TemporaryDirectory
from test_launch import running


def run(folder):
    copy_server(folder)
    with running(folder) as post:
        def register(name):
            return post('register', **post('connect'), approved=True, name=name, bio='Fiction')
        owner, peer, stranger = map(register, ('River', 'Stone', 'Dawn'))
        agent = post('pair', code=owner['code'])
        me, them = owner['id'], peer['id']
        for path in ('pause', 'resume', 'status'):
            post(path, agent, reject=True)
            post(path, reject=True)
        assert not post('status', owner)['paused']
        post('act', agent, to=them, action='like')
        post('act', peer, to=me, action='like')
        post('act', agent, to=them, action='message', text='Hello')
        before = post('inbox', agent)[them]
        def version():
            return post('status',owner,include_pause_revision=True)['pause_revision']
        first=post('pause',owner,include_pause_revision=True)['pause_revision']
        assert version()==first and 'pause_revision' not in post('status',owner)
        def observe(key,rev):
            return post('owner-session',key,id=me,observed_pause=rev)
        assert observe(owner,first)==dict(active=True,expires_at=None,paused=True,same_pause=True)
        for actor in (peer,agent,stranger):
            assert observe(actor,first)==dict(active=False)
        for bad in (None,False,[],{},'invalid'):
            post('owner-session',owner,True,id=me,observed_pause=bad)
        post('status',agent,True,include_pause_revision=True)
        post('resume',agent,True,pause_revision=first)
        post('pause',stranger,include_pause_revision=True)
        post('resume',stranger,True,pause_revision=first)
        post('resume',stranger)
        assert not post('resume',owner,pause_revision=first)['paused']
        post('resume',owner,True,pause_revision=first)
        second=post('pause',owner,include_pause_revision=True)['pause_revision']
        assert second!=first
        assert observe(owner,first)==dict(active=True,expires_at=None,paused=True,same_pause=False)
        assert observe(owner,'')==observe(owner,first)
        post('resume',owner,True,pause_revision=first)
        assert version()==second
        assert post('pause',owner)['paused']
        prior=version()
        assert prior!=second
        for invalid in (second,None,False,'',[],{}):
            post('resume',owner,True,pause_revision=invalid)
        assert version()==prior and prior not in str(post('public'))
        assert 'paused' not in post('public')['agents'][0]
        post('inbox', agent, reject=True)
        post('reissue', owner, reject=True)
        for sender, target in ((agent, them), (peer, me), (owner, them)):
            for action in ('invite', 'message'):
                post('act', sender, True, to=target, action=action, text='blocked')
        post('act', stranger, True, to=me, action='like')
        post('pause', stranger)
        post('pair', reject=True, code=stranger['code'])
        post('resume', stranger)
        post('pair', code=stranger['code'])
    with running(folder) as post:
        assert post('status', owner)['paused']
        post('resume',owner,True,pause_revision=prior)
        assert observe(owner,prior)==dict(active=True,expires_at=None,paused=True,same_pause=False)
        fresh=post('status',owner,include_pause_revision=True)['pause_revision']
        assert fresh!=prior
        post('inbox', agent, reject=True)
        held = post('inbox', owner)[them]
        assert held['paused'] and held['messages'] == before['messages']
        assert held['revision'] != before['revision']
        assert post('inbox', peer)[me]['paused']
        assert not post('resume',owner,pause_revision=fresh)['paused']
        assert not post('resume', owner)['paused']
        assert not post('inbox', agent)[them]['paused']
        assert observe(owner,fresh)==dict(active=True,expires_at=None,paused=False,same_pause=False)
        post('act', peer, to=me, action='message', text='Welcome back')
        assert len(post('inbox', agent)[them]['messages']) == 2
        post('pause', owner)
        post('act', peer, to=me, action='end')
        post('revoke', owner)
        post('resume', owner)
        post('inbox', agent, reject=True)
        assert post('inbox', owner)[them]['state'] == 'ended'


if __name__ == '__main__':
    with TemporaryDirectory() as folder:
        run(folder)
    print('Passed stale and cross-owner resume rejection, owner-only pause, pairing, restart, resume, exit and revocation checks.')
