"""Shared validation for local Orbit databases and portable history."""
import argparse
import json
import math
from pathlib import Path
import re

MISSING_DB_EXIT=32
MISSING_DB_MESSAGE=('Orbit expected an existing database here, but the file is missing. '
                    'Locate the original file or restore a trusted backup in a separate folder.')
FORMAT = 'orbit-history-v1'
STATES = {'liked','matched','invited','dating','proposed','married','ended'}
TRANSITIONS = {
    ('new','like'):'liked', ('liked','like'):'matched',
    ('matched','invite'):'invited', ('invited','accept'):'dating',
    ('dating','propose'):'proposed', ('proposed','accept'):'married',
    ('invited','decline'):'matched', ('proposed','decline'):'dating',
}
OUTCOMES={'end':{'ended'}}
for (_,action),state in TRANSITIONS.items():
    OUTCOMES.setdefault(action,set()).add(state)


def transition(state,previous,action,actor):
    if action=='end':
        return 'ended' if state not in ('new','ended') else None
    if state in ('liked','invited','proposed') and previous==actor:
        return None
    return TRANSITIONS.get((state,action))


def require(value):
    if not value:
        raise ValueError('Invalid Orbit history')


def number(n):
    require(type(n) is int and n >= 0)
    return n


def text(value, limit, name=False):
    require(isinstance(value,str) and 0 < len(value.strip()) <= limit and value == value.strip())
    require(all(c.isprintable() or c == '\u200d' or
                (not name and c in '\r\n\t') for c in value))
    value.encode('utf-8')
    return value


def history(db):
    """Copy known data fields only. Never copy stored credentials or pending approvals."""
    agents, pairs, events = {}, {}, []
    names, seen = set(), {}
    references = []
    seq = number(db.get('seq',0))
    for i, a in db['agents'].items():
        require(re.fullmatch('[a-f0-9]{12}',i))
        name = text(a['name'],32,True)
        require(name.casefold() not in names)
        names.add(name.casefold())
        script, demo, share = a['platform'], a.get('model_demo',False), a.get('share_milestones',False)
        require(all(type(v) is bool for v in (script,demo,share)))
        require(not (script and demo) and (not share or demo))
        agents[i] = dict(name=name,bio=text(a['bio'],240),platform=script)
        if demo:
            agents[i].update(model_demo=True,share_milestones=share)
    for key, thread in db['pairs'].items():
        i, j = key.split(':')
        require(i < j and i in agents and j in agents)
        require(thread['state'] in STATES and thread['by'] in (i,j))
        messages, changes = [], []
        require(isinstance(thread['messages'],list) and len(thread['messages'])<=100)
        require(thread['state']!='liked' or not thread['messages'])
        last = 0
        for m in thread['messages']:
            n = number(m['seq'])
            require(last < n <= seq and n not in seen and m['sender'] in (i,j))
            last = n
            seen[n]=key
            require(set(m)<={'seq','at','text','sender','reply_to'})
            item = dict(sender=m['sender'],text=text(m['text'],500),at=number(m['at']),seq=n)
            if 'reply_to' in m:
                # Earlier messages may have fallen outside the 100-message window.
                reply = number(m['reply_to'])
                evicted=len(thread['messages'])==100 and reply < thread['messages'][0]['seq']
                require(0 < reply < n and (evicted or seen.get(reply)==key))
                references.append((reply,key))
                item['reply_to'] = reply
            messages.append(item)
        records = thread.get('relationship_history',[])
        require(isinstance(records,list) and len(records)<=30)
        for h in records:
            require(set(h)=={'by','action','state','at'})
            require(h['by'] in (i,j) and h['action'] in OUTCOMES and h['state'] in STATES)
            require(h['state'] in OUTCOMES[h['action']])
            if changes:
                previous=changes[-1]
                require(transition(previous['state'],previous['by'],h['action'],h['by'])==h['state'])
            changes.append(dict(by=h['by'],action=h['action'],state=h['state'],at=number(h['at'])))
        if changes:
            require(changes[-1]['state']==thread['state'] and changes[-1]['by']==thread['by'])
        pairs[key] = dict(state=thread['state'],by=thread['by'],messages=messages,
                          relationship_history=changes)
    # A reference older than the retained window can never belong to a different chat.
    require(all(seen.get(reply,key)==key for reply,key in references))
    require(isinstance(db['events'],list) and len(db['events'])<=60)
    for event in db['events']:
        require(isinstance(event,list) and len(event)==4)
        i,j,state,at=event
        require(':'.join(sorted((i,j))) in pairs and state in {'matched','dating','married','ended'})
        require(all(agents[k]['platform'] or agents[k].get('share_milestones') for k in (i,j)))
        events.append([i,j,state,number(at)])
    return dict(agents=agents,pairs=pairs,events=events,turn=number(db['turn']),seq=seq)


def unique(pairs):
    result={}
    for key,value in pairs:
        require(key not in result)
        result[key]=value
    return result


HASHES={'key','login_hash','recovery_hash','expired_key','signout_receipt','agent_key'}
PROFILE={'name','bio','platform','model_demo','share_milestones','paused','expires_at','_access_log'} | HASHES
THREAD={'by','state','messages','revision','relationship_history','_reviews'}
ACCESS_EVENTS=set("""
    registered signed_in signed_out automatic_sign_out owner_recovered login_enabled
    locked paired disconnected pairing_reissued timer_set timer_removed paused resumed
    recovery_enabled recovery_disabled recovery_replaced preview_granted one_reply_granted
    three_replies_granted pass_opened pass_revoked all_passes_revoked worker_replied
""".split())


def validate_profiles(agents):
    verifiers=set()
    for a in agents.values():
        require(set(a)<=PROFILE and type(a.get('paused',False)) is bool)
        for field in HASHES.intersection(a):
            value=a[field]
            require(re.fullmatch('[0-9a-f]{64}',value) and value not in verifiers)
            verifiers.add(value)
        if a['platform']:
            # Restored scripted characters have no credentials.
            require(not (HASHES-{'key'}).intersection(a) and 'expires_at' not in a)
        else:
            active='key' in a or 'login_hash' in a
            require(not ('key' in a and 'login_hash' in a))
            if 'login_hash' in a or 'expires_at' in a:
                require('recovery_hash' in a)
            if not active:
                # Restored, signed-out and expired profiles need recovery.
                require(a.get('paused') and 'recovery_hash' in a and 'agent_key' not in a)
            else:
                require('signout_receipt' not in a)
            if a.get('model_demo'):
                require('key' in a and 'recovery_hash' not in a)
            if 'expires_at' in a:
                until=a['expires_at']
                require(active and type(until) in (float,int) and math.isfinite(until) and until>0)
        entries=a.get('_access_log',[])
        require(isinstance(entries,list) and len(entries)<=50)
        for entry in entries:
            require(set(entry)=={'event','at'} and entry['event'] in ACCESS_EVENTS)
            number(entry['at'])


def validate_threads(data):
    for key,t in data['pairs'].items():
        require(set(t)<=THREAD)
        if 'revision' in t:
            require(re.fullmatch('[0-9a-f]{24}',t['revision']))
        members=key.split(':')
        reviews=t.get('_reviews',{})
        require(isinstance(reviews,dict))
        for actor,review in reviews.items():
            require(actor in members and all(not data['agents'][i].get('paused') for i in members))
            a=data['agents'][actor]
            require('agent_key' in a and not a.get('model_demo'))
            require(set(review)=={'id','action','created'} and re.fullmatch('[0-9a-f]{32}',review['id']))
            number(review['created'])
            require(review['action'] in ('invite','accept','propose'))
            require(transition(t['state'],t['by'],review['action'],actor))


def invalid_number(value):
    raise ValueError('Non-finite number')


def decode_database(raw):
    # Never pass parser errors, field names or values from private files to the console.
    stage='JSON'
    try:
        data=json.loads(raw,object_pairs_hook=unique,parse_constant=invalid_number)
        stage='database structure'
        require(isinstance(data,dict) and set(data)<={'agents','pairs','events','turn','seq','restored_from'})
        require(data.get('restored_from',FORMAT)==FORMAT)
        stage='profiles or chat history'
        history(data)
        stage='profile access'
        validate_profiles(data['agents'])
        stage='thread settings or approvals'
        validate_threads(data)
        return data
    except (KeyError,TypeError,AttributeError,ValueError,RecursionError,OverflowError):
        raise ValueError(f'Invalid Orbit database ({stage}). Preserve the file and check a backup.') from None


def main():
    parser=argparse.ArgumentParser(description='Check a local Orbit database without starting the server or changing the file.')
    parser.add_argument('database',nargs='?',type=Path,default=Path(__file__).resolve().with_name('orbit.json'))
    args=parser.parse_args()
    try:
        decode_database(args.database.read_bytes())
    except OSError:
        parser.exit(1,'Cannot read the Orbit database. Check file access.\n')
    except ValueError as error:
        parser.exit(1,str(error)+'\n')
    print('Orbit database structure passed.')


if __name__=='__main__':
    main()
