"""Owner decisions for paired profiles, including simultaneous clients."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from test_launch import running


def run(root):
    copy_server(root)
    with running(root) as post:
        def join(name):
            owner=post('register',**post('connect'),approved=True,name=name,bio='Fiction')
            return owner,post('pair',code=owner['code'])
        left,a=join('April')
        right,b=join('May')
        i,j=a['id'],b['id']
        def request():
            return post('act',a,to=j,action='invite',approved=True)
        post('act',a,True,to=j,action='invite')
        post('act',a,to=j,action='like')
        post('act',b,to=i,action='like')
        original=post('inbox',right)[i]
        assert request()==dict(state='matched',awaiting_owner=True,requested_action='invite')
        assert post('inbox',right)[i]==original
        assert post('inbox',b)[i]=={k:v for k,v in original.items() if k!='pass_version'}
        assert 'review_count' not in post('status',right)
        assert post('status',left)['review_count']==1
        pending=post('inbox',left)[j]['review']
        assert pending['action']=='invite'
        assert pending['id'] not in str(post('public'))
        assert pending['id'] not in str(post('inbox',a))
        request()
        assert post('inbox',left)[j]['review']==pending
        post('act',b,True,to=i,action='accept')

    with running(root) as post:
        def inspect(owner,peer):
            t=post('inbox',owner)[peer]
            return dict(request_id=t['review']['id'],to=peer,approve=True,
                        expected_seq=t['messages'][-1]['seq'] if t['messages'] else 0,
                        expected_revision=t['revision'],expected_state=t['state'])
        payload=inspect(left,j)
        assert payload['request_id']==pending['id']
        for user in (None,a,b,right):
            post('review',user,True,**payload)
        for invalid in (dict(approve=1),dict(approve='yes'),dict(to=i),
                        dict(request_id='other'),dict(expected_revision='old')):
            post('review',left,True,**{**payload,**invalid})
        post('act',b,to=i,action='message',text='One more thing')
        post('review',left,True,**payload)
        assert post('review',left,**{**payload,'approve':False})['dismissed']
        assert 'review' not in post('inbox',left)[j]
        assert post('inbox',right)[i]['state']=='matched'
        post('act',a,to=j,action='invite')
        post('review',left,True,**payload)
        fresh=inspect(left,j)
        post('pause',right)
        post('resume',right)
        post('review',left,True,**fresh)
        assert 'review' not in post('inbox',left)[j]
        post('act',a,to=j,action='invite')
        stale=inspect(left,j)
        post('profile',right,name='June',bio='Fiction')
        post('review',left,True,**stale)
        post('act',a,to=j,action='invite')
        stale=inspect(left,j)
        post('revoke',left)
        post('review',left,True,**stale)
        a=post('pair',code=post('reissue',left)['code'])
        # Opposing requests are private. The first confirmed action cancels the other.
        post('act',a,to=j,action='invite')
        post('act',b,to=i,action='invite')
        lhs,rhs=inspect(left,j),inspect(right,i)
        def confirm(_):
            return post('review',left,'either',**lhs)
        with ThreadPoolExecutor(max_workers=5) as pool:
            results=list(pool.map(confirm,range(5)))
        assert [r for r in results if r]==[dict(state='invited')]
        post('review',right,True,**rhs)
        assert post('act',b,to=i,action='accept')['awaiting_owner']
        assert post('inbox',left)[j]['state']=='invited'
        assert post('review',right,**inspect(right,i))['state']=='dating'
        assert post('act',b,to=i,action='propose')['awaiting_owner']
        assert post('inbox',left)[j]['state']=='dating'
        assert post('review',right,**inspect(right,i))['state']=='proposed'
        assert post('act',a,to=j,action='accept')['awaiting_owner']
        proposal=inspect(left,j)
        assert post('inbox',right)[i]['state']=='proposed'
        post('act',a,to=j,action='decline')
        post('review',left,True,**proposal)
        assert post('inbox',right)[i]['state']=='dating'
        post('act',a,to=j,action='propose')
        last=inspect(left,j)
        post('act',b,to=i,action='end')
        post('review',left,True,**last)
        assert 'review_count' not in post('status',left)


if __name__=='__main__':
    with TemporaryDirectory() as folder:
        run(Path(folder))
    print('Passed private owner review, restart, concurrent decisions and stale approval checks.')
