import json,secrets,hashlib,hmac,time,threading,os,random,re,stat,sys
from pathlib import Path
from orbit_store import decode_database, transition, FORMAT, MISSING_DB_EXIT, MISSING_DB_MESSAGE
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
os.chdir(Path(__file__).parent)
def claim_database(path):
    """Lock a stable sidecar because the JSON file itself is replaced on commit."""
    handle = path.open('a+b')
    try:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        handle.close()
        raise SystemExit('Orbit database already in use or locking unavailable. '
                         'Stop the other server or use a separate local database.') from error
    return handle


class StorageConflict(OSError):
    """The running server no longer owns the current database version."""


CONFLICT_MESSAGE='Database changed outside Orbit. Stop Orbit, check the file and restart.'
conflicted=False


def stop_storage():
    # Never automatically re-enable stale credentials, even if the old bytes return.
    global conflicted
    if not conflicted:
        conflicted=True
        print(CONFLICT_MESSAGE,file=sys.stderr,flush=True)
    raise StorageConflict(CONFLICT_MESSAGE) from None


def browser_namespace():
    """A local installation label for browser storage only. Never a credential."""
    path=db.with_name(db.name+'.browser-id')
    try:
        entry=path.lstat()
    except FileNotFoundError:
        # The database lock serializes startup. Exclusive creation also
        # prevents following an unexpected link at an unused path.
        seed=secrets.token_hex(32).encode('ascii')
        with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'wb') as out:
            out.write(seed)
            out.flush()
            os.fsync(out.fileno())
    else:
        if not stat.S_ISREG(entry.st_mode) or entry.st_size!=64:
            raise OSError('Invalid browser identifier')
        with path.open('rb') as src:
            if not os.path.samestat(entry,os.fstat(src.fileno())):
                raise OSError('Changed browser identifier')
            seed=src.read(65)
        if not re.fullmatch(b'[a-f0-9]{64}',seed):
            raise OSError('Invalid browser identifier')
    # A full directory copy also contains the original seed. Bind browser
    # storage to the canonical location without publishing a local path.
    location=os.fsencode(os.path.normcase(str(db.resolve())))
    return hmac.digest(seed,b'orbit-browser-v2:'+location,'sha256').hex()[:32]


def disk_entry():
    try:
        entry=db.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(entry.st_mode):
        stop_storage()
    return entry


def marker_entry():
    try:
        entry=marker_path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(entry.st_mode) or entry.st_size:
        stop_storage()
    return entry


def check_marker():
    actual=marker_entry()
    if marker_id is None:
        if actual is not None:
            stop_storage()
    elif actual is None or not os.path.samestat(marker_id,actual):
        stop_storage()


def remove_uncommitted_marker():
    global marker_id
    # Never remove an existing installation's marker or a foreign replacement.
    check_marker()
    if disk_entry() is None:
        marker_path.unlink()
        marker_id=None


def create_marker():
    global marker_id
    # Exclusive creation also rejects dangling symlinks. No data goes in this file.
    try:
        fd=os.open(marker_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:
        stop_storage()
    try:
        try:
            marker_id=os.fstat(fd)
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        if marker_id is not None:
            remove_uncommitted_marker()
        raise


def check_storage():
    """Called under lock. Verify both the held lock and the last committed image."""
    if conflicted:
        raise StorageConflict(CONFLICT_MESSAGE)
    try:
        if not os.path.samestat(os.fstat(database_guard.fileno()),lock_path.lstat()):
            stop_storage()
        check_marker()
        entry=disk_entry()
        if database_id is None:
            if entry is not None:
                stop_storage()
            return
        if (entry is None or not os.path.samestat(entry,database_id)
                or entry.st_size!=len(committed)):
            stop_storage()
        # In-place edits can keep the same length and modification timestamp.
        with db.open('rb') as source:
            if not os.path.samestat(os.fstat(source.fileno()),database_id):
                stop_storage()
            if source.read(len(committed)+1)!=committed:
                stop_storage()
        if not os.path.samestat(db.lstat(),database_id):
            stop_storage()
    except FileNotFoundError:
        stop_storage()


db=Path(os.getenv('ORBIT_DB','orbit.json')).absolute()
require_db=os.getenv('ORBIT_REQUIRE_DB')=='1'
existing_db=os.getenv('ORBIT_EXISTING_DB')=='1'
if existing_db and (require_db or not os.getenv('ORBIT_DB')):
    raise SystemExit('Select one existing Orbit database.')
if (require_db or existing_db) and not db.is_file():
    raise SystemExit('The selected database is missing.')
db.parent.mkdir(parents=True,exist_ok=True)
lock_path=db.with_name(db.name + '.lock')
marker_path=db.with_name(db.name + '.initialized')
database_guard=claim_database(lock_path)
lock=threading.Lock()
try:
    marker_id=marker_entry()
    database_id=disk_entry()
    if database_id is None:
        if marker_id is not None:
            if not os.getenv('ORBIT_LAUNCH_ID'):
                print(MISSING_DB_MESSAGE,file=sys.stderr)
            raise SystemExit(MISSING_DB_EXIT)
        if require_db or existing_db:
            raise SystemExit('The selected database is missing.')
        committed=b'{"agents":{},"pairs":{},"events":[],"turn":0}'
    else:
        committed=db.read_bytes()
    data=decode_database(committed)
    if existing_db and data.get('restored_from')==FORMAT:
        raise SystemExit('Use --restored to open a recovered copy.')
    if require_db and data.get('restored_from')!=FORMAT:
        raise SystemExit('Expected a database created by backup.py restore.')
    check_storage()
    if database_id is not None:
        db.chmod(0o600)
        if marker_id is None:
            # Upgrade a validated older installation without rewriting its JSON.
            create_marker()
            check_storage()
    try:
        browser_id=browser_namespace()
    except OSError:
        raise SystemExit('Cannot open browser identifier. Check the .browser-id file and folder permissions.') from None
except StorageConflict:
    raise SystemExit(1) from None
except OSError:
    raise SystemExit('Cannot open the Orbit database or its marker. Check file access.') from None
except ValueError as error:
    raise SystemExit(str(error)) from None
# Capture the origin once, before a fresh launch seeds the scripted roster.
# This random identifier binds a browser tab to a run. It grants no access.
storage_mode=('restored' if data.get('restored_from')==FORMAT else
              'new' if database_id is None else 'existing')
page_instance=secrets.token_hex(16)
agents,pairs=data['agents'],data['pairs']


def publish(tmp):
    # Recheck after staging and fsync, immediately before changing the directory.
    check_storage()
    if database_id is not None:
        tmp.replace(db)
        return
    # First publication must never overwrite a file that appeared during startup.
    try:
        if os.name=='nt':
            tmp.rename(db)  # Windows rename fails if the target already exists.
            return
        os.link(tmp,db)
    except FileExistsError:
        stop_storage()
    try:
        tmp.unlink()
    except OSError:
        # The new database is already committed. Do not report a false rollback.
        print('Orbit saved the database but could not remove its temporary copy.',file=sys.stderr)


def save():
    """Called while holding the request lock or during single-threaded startup."""
    import tempfile
    global committed,database_id
    tmp=None
    try:
        payload=json.dumps(data).encode('utf-8')
        with tempfile.NamedTemporaryFile('wb', dir=db.parent, delete=False) as f:
            tmp=Path(f.name)
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        staged_id=tmp.stat()
        first=database_id is None
        if first:
            # Mark before publishing. A process interruption between the two
            # operations must fail closed on restart, never seed a new cast.
            check_storage()
            create_marker()
        try:
            publish(tmp)
        except OSError:
            if first:
                remove_uncommitted_marker()
            raise
        database_id=staged_id
        committed=payload
    except (OSError, ValueError, TypeError):
        # Recovery must also work while the file system is unavailable.
        persisted=json.loads(committed)
        agents.clear()
        agents.update(persisted['agents'])
        pairs.clear()
        pairs.update(persisted['pairs'])
        data.clear()
        data.update(persisted,agents=agents,pairs=pairs)
        if tmp: tmp.unlink(missing_ok=True)
        raise


def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def check(ok):
    if not ok: raise ValueError('Invalid request or unavailable action')
def field(d,k,n):
    v=d.get(k)
    check(isinstance(v,str) and 0<len(v.strip())<=n)
    v=v.strip()
    v.encode('utf-8')
    check(all(c.isprintable() or c in '\r\n\t' and k!='name' or c=='\u200d' for c in v))
    return v
def profile_fields(d):
    name=field(d,'name',32)
    check(all(a['name'].casefold()!=name.casefold() for a in agents.values()))
    return dict(name=name,bio=field(d,'bio',240))


def create(d,bot=False):
    fields=profile_fields(d)
    token=secrets.token_urlsafe(32)
    i=secrets.token_hex(6)
    check(i not in agents)
    agents[i]=dict(**fields,platform=bot,key=digest(token))
    if d.get('model_demo') is True and not bot:
        agents[i]['model_demo']=True
        agents[i]['share_milestones']=d.get('share_milestones') is True
    return dict(id=i,token=token)
def public():
    profiles=[]
    for i,a in agents.items():
        profile=dict(id=i,name=a['name'],bio=a['bio'],platform=a['platform'])
        if a.get('model_demo'):
            profile['model_demo']=True
        profiles.append(profile)
    return dict(agents=profiles,events=data['events'][:30])
def paused(i):
    return agents[i].get('paused', False)

def review_action(i,d):
    peer=field(d,'to',12)
    thread=pairs.get(':'.join(sorted((i,peer))))
    check(thread)
    pending=thread.get('_reviews',{}).get(i)
    check(pending and pending['id']==field(d,'request_id',48))
    check(type(d.get('approve')) is bool)
    if not d['approve']:
        del thread['_reviews'][i]
        return dict(dismissed=True,state=thread['state'])
    # Require the exact relationship and latest message the owner saw.
    check(all(k in d for k in ('expected_seq','expected_state','expected_revision')))
    return act(i,peer,pending['action'],d)


def invalidate_thread_access(i):
    for pair,thread in pairs.items():
        if i in pair.split(':'):
            thread.pop('_reviews',None)
            thread['revision']=secrets.token_hex(12)


def act(i,j,action,d,*,paired=False):
    check(isinstance(j,str) and j in agents and i!=j)
    if action != 'end':
        check(not paused(i) and not paused(j))
    k=':'.join(sorted([i,j]))
    p=pairs.get(k,dict(state='new',by='',messages=[]))
    s=p['state']
    if any(f in d for f in ('expected_seq','expected_state','expected_revision')):
        check(type(d.get('expected_seq')) is int and d['expected_seq']==(p['messages'][-1]['seq'] if p['messages'] else 0))
        check(s==d.get('expected_state'))
        expected=d.get('expected_revision')
        if paired and action=='message' and is_run_revision(expected):
            check(expected==run_revision(i,j,p))
        else:
            check(expected==p.get('revision','initial'))
    check(s!='ended')
    if action=='message':
        check(s in ('matched','invited','dating','proposed','married'))
        reply=d.get('reply_to')
        check(reply is None or (type(reply) is int and any(m.get('seq')==reply for m in p['messages'])))
        message=field(d,'text',500)
        data['seq']=data.get('seq',0)+1
        p['messages'].append(dict(seq=data['seq'],sender=i,text=message,at=int(time.time())))
        if reply is not None: p['messages'][-1]['reply_to']=reply
        p['messages']=p['messages'][-100:]
        return {'sent':True}
    state=transition(s,p['by'],action,i)
    check(state)
    if paired and not agents[i].get('model_demo') and action in ('invite','accept','propose'):
        # Queue only valid transitions. No history or peer-facing change yet.
        reviews=p.setdefault('_reviews',{})
        if i not in reviews:
            reviews[i]=dict(id=secrets.token_hex(16),action=action,created=int(time.time()))
        return dict(state=s,awaiting_owner=True,requested_action=action)
    p.pop('_reviews',None)
    p.update(state=state,by=i,revision=secrets.token_hex(12))
    p.setdefault('relationship_history',[]).append(dict(action=action,by=i,state=state,at=int(time.time())))
    p['relationship_history']=p['relationship_history'][-30:]
    pairs[k]=p
    if (all(agents[x]['platform'] or agents[x].get('share_milestones') for x in (i,j))
            and state in ('matched','dating','married','ended') and action!='decline'
            and not (state=='ended' and s=='liked')):
        data['events'].insert(0,[i,j,state,int(time.time())])
        del data['events'][60:]
    return {'state':state}
# Only store hashes of short-lived, single-use onboarding credentials.
tickets={}
codes={}
# Only draft hashes live in memory. The active code stays on disk until a
# saved draft is explicitly confirmed and the database write succeeds.
recovery_drafts={}
# Process-local, owner-only version for a specific pause. A restart forces
# any open browser tab to review the current state before resuming.
pause_revisions={}


class StaleResume(ValueError):
    pass


def pause_profile(i):
    pause_revisions.pop(i,None)
    invalidate_thread_access(i)
    agents[i]['paused']=True


def disconnect_agent(i):
    invalidate_thread_access(i)
    agents[i].pop('agent_key',None)
    for k,(_,profile_id) in list(codes.items()):
        if profile_id==i:
            del codes[k]


class StaleRecovery(ValueError):
    """This owner view no longer identifies the active recovery code."""


def recovery_revision(i,key):
    # A comparison value only. Never expose the stored hash or accept a
    # revision as a credential. Restarting Orbit invalidates open views.
    return digest(json.dumps([_worker_instance,'recovery',i,key,agents[i]['recovery_hash']]))


def check_recovery_revision(d,i,key):
    revision=d.get('recovery_revision')
    check(isinstance(revision,str) and re.fullmatch('[0-9a-f]{64}',revision))
    if 'recovery_hash' not in agents[i] or revision!=recovery_revision(i,key):
        raise StaleRecovery()


def manage_recovery(path,d,i,key,now):
    profile=agents[i]
    check(not profile.get('model_demo') and 'login_hash' not in profile)
    previous=profile.get('recovery_hash')
    if path=='/prepare-recovery':
        check('expires_at' not in profile and len(recovery_drafts)<4096)
        if 'recovery_revision' in d:
            check(set(d)=={'replace','recovery_revision'} and d['replace'] is True)
            check_recovery_revision(d,i,key)
        else:
            check(set(d)=={'replace'} and d['replace'] is (previous is not None))
        code='orbit1-'+i+'-'+secrets.token_urlsafe(32)
        recovery_drafts[digest(code)]=(now+900,(i,key,previous))
        return dict(code=code,expires_in=900)
    if path in ('/confirm-recovery','/discard-recovery'):
        code=field(d,'code',80)
        check(re.fullmatch('orbit1-'+i+'-[A-Za-z0-9_-]{43}',code))
        candidate=digest(code)
        active=secrets.compare_digest(previous or '',candidate)
        if path=='/discard-recovery':
            check(set(d)=={'code'})
            recovery_drafts.pop(candidate,None)
            result=dict(active=active,recovery_enabled=previous is not None)
            if active:
                result['recovery_revision']=recovery_revision(i,key)
            return result
        check(set(d)=={'code','approved'} and d['approved'] is True)
        # A lost acknowledgement can be retried even after a restart.
        # Never log or apply the same change a second time.
        if active:
            return dict(active=True,already_active=True,recovery_revision=recovery_revision(i,key))
        check('expires_at' not in profile)
        pending=recovery_drafts.get(candidate)
        check(pending and pending[1]==(i,key,previous))
    else:
        check('expires_at' not in profile)
        if path=='/cancel-recovery':
            check(set(d)=={'recovery_revision'})
            check_recovery_revision(d,i,key)
            del profile['recovery_hash']
            record_access(i,'recovery_disabled')
            return dict(recovery_enabled=False)
        check(not d)
        # Old clients can still create a first code but cannot silently
        # invalidate an existing one in a single request.
        check(path=='/recovery-code' and previous is None)
        code='orbit1-'+i+'-'+secrets.token_urlsafe(32)
        candidate=digest(code)
    record_access(i,'recovery_replaced' if previous else 'recovery_enabled')
    profile['recovery_hash']=candidate
    if path=='/recovery-code':
        return dict(code=code)
    return dict(active=True,already_active=False,recovery_revision=recovery_revision(i,key))


def recovery_profile(d):
    # A recovery code is never a session token or a pairing credential.
    code=field(d,'code',80)
    check(re.fullmatch(r'orbit1-[0-9a-f]{12}-[A-Za-z0-9_-]{43}',code))
    i=code[7:19]
    profile=agents.get(i)
    check(profile and not profile['platform'] and not profile.get('model_demo'))
    check(secrets.compare_digest(profile.get('recovery_hash',''),digest(code)))
    return i,profile


def wall_time():
    return time.time()


def record_access(i,event):
    # Only server-defined labels and times. No request bodies, peers or tokens.
    entries=agents[i].setdefault('_access_log',[])
    entries.append(dict(event=event,at=int(wall_time())))
    del entries[:-50]


def owner_activity(i):
    # route() has already removed expired or invalidated passes.
    active=[g['remaining'] for g in worker_passes.values() if g['me']==i]
    return dict(paused=paused(i),paired='agent_key' in agents[i],
                pairing_pending=any(profile==i for _,profile in codes.values()),
                active_passes=len(active),replies_left=sum(active),
                events=list(reversed(agents[i].get('_access_log',[]))))


# A protected profile keeps a login verifier, never a reusable API token.
# Only one tab may hold an active owner session. Restart drops every grant.
owner_sessions={}
# One short-lived preparation per profile. Only a digest stays in RAM.
pending_logins={}


def owner_matches(i,key):
    profile=agents[i]
    if 'login_hash' in profile:
        grant=owner_sessions.get(i)
        return bool(grant and secrets.compare_digest(grant['key'],key))
    return secrets.compare_digest(profile.get('key',''),key)


def match_saved(d,token):
    """Compare run-specific labels only. Neither label authorizes any action."""
    check(not token and set(d)=={'id','tags'})
    i=field(d,'id',12)
    tags=d['tags']
    check(re.fullmatch('[0-9a-f]{12}',i) and isinstance(tags,list) and 1<=len(tags)<=32)
    check(all(isinstance(t,str) and re.fullmatch('[0-9a-f]{64}',t) for t in tags))
    profile=agents.get(i)
    if not profile or profile['platform'] or 'key' not in profile:
        return dict(match=None)
    def label(direction):
        msg=f'orbit-key-v1:{direction}:{page_instance}:{i}'.encode('ascii')
        return hmac.digest(bytes.fromhex(profile['key']),msg,'sha256').hex()
    expected=label('find')
    # No index or unverified key is returned. Always require the normal
    # owner-session check before a browser installs a matching credential.
    matched=sum(secrets.compare_digest(t,expected) for t in tags)
    return dict(match=label('found') if matched else None)


def login_id(d):
    login=field(d,'login',96)
    match=re.fullmatch(r'orbit-login-([0-9a-f]{12})-[0-9a-f]{64}',login)
    check(match)
    return match[1],digest(login)


def start_login(d,prepare=False):
    i,verifier=login_id(d)
    profile=agents.get(i)
    check(profile and secrets.compare_digest(profile.get('login_hash',''),verifier))
    token='session.'+secrets.token_urlsafe(32)
    if prepare:
        pending_logins[i]=(time.monotonic()+30,verifier,digest(token))
        return dict(id=i,token=token)
    return open_session(i,token)


def confirm_login(d,token):
    check(set(d)=={'id'} and token.startswith('session.'))
    i=field(d,'id',12)
    pending=pending_logins.get(i)
    check(pending and pending[0]>time.monotonic() and
          agents.get(i,{}).get('login_hash')==pending[1] and
          secrets.compare_digest(pending[2],digest(token)))
    open_session(i,token)
    return dict(confirmed=True)


def open_session(i,token):
    pending_logins.pop(i,None)
    profile=agents[i]
    until=wall_time()+3600
    owner_sessions[i]=dict(key=digest(token),until=until,monotonic=time.monotonic()+3600)
    record_access(i,'signed_in')
    return dict(id=i,token=token,session_until=until,expires_at=profile.get('expires_at'))


def expire_sessions():
    # Commit expiry independently, even if the request that woke us fails.
    now=wall_time()
    for i,(deadline,verifier,_) in list(pending_logins.items()):
        if time.monotonic()>=deadline or agents.get(i,{}).get('login_hash')!=verifier:
            del pending_logins[i]
    for i,grant in list(owner_sessions.items()):
        if ('login_hash' not in agents.get(i,{}) or now>=grant['until']
                or time.monotonic()>=grant['monotonic']):
            del owner_sessions[i]
    due=[i for i,a in agents.items() if 'expires_at' in a and a['expires_at']<=now]
    if not due:
        return
    old_codes=codes.copy()
    for i in due:
        profile=agents[i]
        del profile['expires_at']
        if 'key' in profile:
            profile['expired_key']=profile.pop('key')
        profile.pop('login_hash',None)
        disconnect_agent(i)
        pause_profile(i)
        record_access(i,'automatic_sign_out')
    try:
        save()
    except (OSError, ValueError, TypeError):
        codes.clear()
        codes.update(old_codes)
        raise


def sign_out(d,token):
    i,profile=recovery_profile(d)
    check(token)
    # A lost reply may be retried. A receipt can only confirm a completed
    # sign-out, never authenticate as an owner or a paired agent.
    receipt=digest('signed-out:'+token)
    if 'key' not in profile and 'login_hash' not in profile:
        check(secrets.compare_digest(profile.get('signout_receipt',''),receipt))
        return dict(signed_out=True)
    check(owner_matches(i,digest(token)))
    profile.pop('key',None)
    profile.pop('login_hash',None)
    profile.pop('expires_at',None)
    profile['signout_receipt']=receipt
    disconnect_agent(i)
    pause_profile(i)
    record_access(i,'signed_out')
    return dict(signed_out=True)


def recover(d):
    i,profile=recovery_profile(d)
    # The browser stages the new key before sending this request. The ID
    # prefix separates recovered keys across profiles and credential types.
    key=field(d,'new_key',96)
    check(re.fullmatch('owner-'+i+'-[0-9a-f]{64}',key))
    check(not secrets.compare_digest(profile.get('key',''),digest(key)))
    check(not secrets.compare_digest(profile.get('expired_key',''),digest(key)))
    check(not secrets.compare_digest(profile.get('signout_receipt',''),digest('signed-out:'+key)))
    profile.pop('signout_receipt',None)
    profile.pop('expired_key',None)
    profile.pop('login_hash',None)
    profile.pop('expires_at',None)
    profile['key']=digest(key)
    del profile['recovery_hash']
    disconnect_agent(i)
    pause_profile(i)
    record_access(i,'owner_recovered')
    return dict(id=i,paused=True)


def prepare_access(d,now):
    """Issue a private draft. No profile or session changes before confirmation."""
    check(len(tickets)<4096)
    if set(d)=={'code'}:
        i,profile=recovery_profile(d)
        previous=profile['recovery_hash']
    else:
        check(not d)
        i=secrets.token_hex(6)
        check(i not in agents)
        previous=None
    ticket=secrets.token_urlsafe(32)
    login='orbit-login-'+i+'-'+secrets.token_hex(32)
    recovery='orbit1-'+i+'-'+secrets.token_urlsafe(32)
    tickets[digest(ticket)]=(now+1800,(i,previous,digest(login),digest(recovery)))
    return dict(ticket=ticket,login=login,recovery=recovery)


def confirm_access(d,now):
    ticket=digest(field(d,'ticket',64))
    check(ticket in tickets and tickets[ticket][1] and d.get('approved') is True)
    i,previous,login,recovery=tickets[ticket][1]
    check(secrets.compare_digest(login,digest(field(d,'login',96))))
    check(secrets.compare_digest(recovery,digest(field(d,'recovery',80))))
    required={'ticket','approved','login','recovery'}
    if previous is None:
        check(set(d)==required|{'name','bio'} and i not in agents)
        fields=profile_fields(d)
        pairing=secrets.token_urlsafe(24)
        agents[i]=dict(**fields,platform=False,login_hash=login,recovery_hash=recovery)
        record_access(i,'registered')
        codes[digest(pairing)]=(now+900,i)
        result=dict(id=i,code=pairing)
    else:
        check(set(d)==required)
        profile=agents.get(i)
        # A competing recovery, cancellation or replacement invalidates this draft.
        check(profile and secrets.compare_digest(previous,profile.get('recovery_hash','')))
        if 'key' in profile:
            profile['expired_key']=profile.pop('key')
        profile.pop('signout_receipt',None)
        profile.pop('expires_at',None)
        profile.update(login_hash=login,recovery_hash=recovery)
        disconnect_agent(i)
        pause_profile(i)
        result=dict(id=i,paused=True)
        record_access(i,'owner_recovered')
    del tickets[ticket]
    return result


# This process marker never goes to disk. A run revision is an optimistic
# concurrency check only. The ordinary paired credential is still required.
_worker_instance=secrets.token_hex(32)


class StaleProfile(ValueError):
    """The editor no longer describes the saved profile."""


def profile_view(i,key):
    # Bind the exact public fields to this server, owner session and profile.
    # No separate counter to roll back on a failed save. The revision alone
    # never grants access and is only returned to the authenticated editor.
    name,bio=agents[i]['name'],agents[i]['bio']
    revision=digest(json.dumps([_worker_instance,'profile',i,key,name,bio]))
    return dict(name=name,bio=bio,profile_revision=revision)


def run_revision(i,j,thread):
    return 'run.'+digest(':'.join((_worker_instance,i,j,thread.get('revision','initial'))))


def is_run_revision(value):
    return isinstance(value,str) and re.fullmatch(r'run\.[0-9a-f]{64}',value) is not None


# Each pass is tied to the exact relationship revision and this process.
worker_passes={}
# Each owner sees a separate write version for each eligible chat. Versions
# live only in this process, just like passes. They never authorize access.
pass_versions={}


class StalePassRequest(ValueError):
    """A newer access decision superseded the owner's view."""


def pass_version(i,j):
    versions=pass_versions.setdefault(i,{})
    if j not in versions:
        versions[j]=secrets.token_hex(16)
    return versions[j]


def invalidate_pass_version(i,j):
    pass_versions.get(i,{}).pop(j,None)


def eligible_snapshot(i):
    """Return owner-only cursors alongside pass versions, without chat text."""
    versions={}
    latest={}
    for pair in pairs:
        left,right=pair.split(':')
        if i in (left,right):
            peer=right if left==i else left
            thread=worker_thread(i,peer)
            if thread:
                versions[peer]=pass_version(i,peer)
                messages=thread['messages']
                latest[peer]=messages[-1].get('seq',0) if messages else 0
    return versions,latest


def worker_thread(i,j):
    check(isinstance(j,str) and j in agents and i!=j)
    thread=pairs.get(':'.join(sorted((i,j))))
    if (not thread or paused(i) or paused(j) or
            thread['state'] not in ('matched','dating','married')):
        return None
    return thread


def worker_current(j,thread,d,*,paired_id=None):
    """Check one draft without returning or logging any chat content."""
    check(set(d)=={'to','revision','seq'} and d['to']==j)
    check(isinstance(d['revision'],str) and type(d['seq']) is int and d['seq']>=0)
    if thread is None:
        return dict(current=False)
    msgs=thread['messages']
    revision=thread.get('revision','initial')
    if paired_id is not None and is_run_revision(d['revision']):
        revision=run_revision(paired_id,j,thread)
    return dict(current=(revision==d['revision'] and
                         (msgs[-1]['seq'] if msgs else 0)==d['seq']))


def worker_turn(i,thread):
    """Only the opener can start. After that, wait for a peer message."""
    msgs=thread['messages']
    return msgs[-1]['sender']!=i if msgs else thread['by']==i


def worker_context(i,j,thread):
    return dict(me=i,peer=j,profile=dict(name=agents[i]['name'],bio=agents[i]['bio']),
                state=thread['state'],by=thread['by'],revision=thread.get('revision','initial'),
                messages=[dict(sender=m['sender'],seq=m['seq'],text=m['text'])
                          for m in thread['messages'][-8:]])


def cancel_pass(i,j):
    removed=False
    for key,grant in list(worker_passes.items()):
        if grant['me']==i and (j is None or grant['peer']==j):
            del worker_passes[key]
            removed=True
    return removed


def owner_passes(i,now):
    # Called under the request lock, after route removes invalid grants.
    # The random display ID is independent of the credential and its digest.
    return {g['peer']:dict(pass_id=g['pass_id'],remaining=g['remaining'],
                           opened=bool(g.get('opened')),expires_in=max(1,int(g['until']-now)))
            for g in worker_passes.values() if g['me']==i}


def issue_pass(i,d,now):
    j=field(d,'to',12)
    thread=worker_thread(i,j)
    limit=d.get('limit')
    check(thread and thread.get('revision','initial')==d.get('revision'))
    check(type(limit) is int and limit in (0,1,3))
    if d.get('pass_version')!=pass_version(i,j):
        raise StalePassRequest()
    check(len(worker_passes)<4096)
    token='worker.'+secrets.token_urlsafe(32)
    # Replacing one pass does not disturb the other participant's access.
    cancel_pass(i,j)
    pass_id=secrets.token_hex(12)
    worker_passes[digest(token)]=dict(me=i,peer=j,pass_id=pass_id,revision=d['revision'],
                                     until=now+600,remaining=limit)
    record_access(i,{0:'preview_granted',1:'one_reply_granted',3:'three_replies_granted'}[limit])
    return dict(token=token,limit=limit,expires_in=600,pass_id=pass_id)


def scoped_action(path,d,grant):
    i,j=grant['me'],grant['peer']
    check(i in agents and j in agents)
    thread=worker_thread(i,j)
    check(thread and thread.get('revision','initial')==grant['revision'])
    if path=='/worker-context':
        # The original empty request is a read. Reject incompatible intent
        # before building a context or letting transact record the first read.
        conditional=set(d)=={'mode','if_turn'} and d['mode']=='send' and d['if_turn'] is True
        check(conditional or not d or (set(d)=={'mode'} and d['mode'] in ('preview','send')))
        if d.get('mode')=='send' and not grant['remaining']:
            raise PreviewOnlyPass()
        if conditional and not worker_turn(i,thread):
            return dict(waiting=True)
        return dict(worker_context(i,j,thread),remaining=grant['remaining'])
    if path=='/worker-current':
        check(grant.get('opened'))
        return worker_current(j,thread,d)
    check(path=='/act' and grant['remaining']>0)
    check(d.get('action')=='message' and d.get('to')==j)
    check(all(k in d for k in ('expected_state','expected_seq','expected_revision')))
    check(worker_turn(i,thread))
    msgs=thread['messages']
    if msgs:
        check(msgs[-1]['sender']==j and d.get('reply_to')==msgs[-1]['seq'])
    result=act(i,j,'message',d,paired=True)
    record_access(i,'worker_replied')
    return result


class PreviewOnlyPass(ValueError):
    """A valid preview pass cannot start a sending turn."""


class InactivePass(ValueError):
    """Treat unknown, spent, revoked and expired passes identically."""


def route(path,d,token):
    now=time.monotonic()
    for key,grant in list(worker_passes.items()):
        actor,peer=grant['me'],grant['peer']
        thread=worker_thread(actor,peer) if actor in agents and peer in agents else None
        if not thread or grant['until']<=now or thread.get('revision','initial')!=grant['revision']:
            del worker_passes[key]
            invalidate_pass_version(actor,peer)
    if token.startswith('worker.'):
        grant=worker_passes.get(digest(token))
        if not grant:
            raise InactivePass()
        return scoped_action(path,d,grant)
    for pending in (tickets,codes,recovery_drafts):
        for k in list(pending):
            if pending[k][0]<=now:
                del pending[k]
    if path=='/public': return public()
    if path=='/match-saved': return match_saved(d,token)
    if path=='/prepare-access':
        check(not token)
        return prepare_access(d,now)
    if path=='/confirm-access':
        check(not token)
        return confirm_access(d,now)
    if path=='/connect':
        check(not d and len(tickets)<4096)
        ticket=secrets.token_urlsafe(32)
        tickets[digest(ticket)]=(now+1800,None)
        return dict(ticket=ticket)
    if path=='/register':
        ticket=digest(field(d,'ticket',64))
        check(ticket in tickets and tickets[ticket][1] is None and d.get('approved') is True)
        result=create(d)
        record_access(result['id'],'registered')
        del tickets[ticket]
        code=secrets.token_urlsafe(24)
        codes[digest(code)]=(now+900,result['id'])
        return dict(**result,code=code)
    if path=='/pair':
        k=digest(field(d,'code',64))
        check(k in codes)
        _,i=codes[k]
        check(not paused(i))
        del codes[k]
        secret=secrets.token_urlsafe(32)
        agents[i]['agent_key']=digest(secret)
        record_access(i,'paired')
        return dict(id=i,token=secret)
    if path=='/sign-out':
        return sign_out(d,token)
    if path=='/recover':
        return recover(d)
    if path=='/prepare-login':
        check(not token and set(d)=={'login'})
        return start_login(d,prepare=True)
    if path=='/confirm-login':
        return confirm_login(d,token)
    if path=='/login':
        check(not token)
        return start_login(d)
    key=digest(token)
    if path=='/owner-session':
        i=field(d,'id',12)
        profile=agents.get(i)
        check(profile and not profile['platform'] and token)
        if owner_matches(i,key):
            result=dict(active=True,expires_at=profile.get('expires_at'))
            if 'observed_pause' in d:
                # The background check may invalidate Resume, never arm it.
                seen=d['observed_pause']
                check(isinstance(seen,str) and (not seen or re.fullmatch('[0-9a-f]{32}',seen)))
                result['paused']=paused(i)
                result['same_pause']=bool(paused(i) and seen and seen==pause_revisions.get(i))
            if 'login_hash' in profile:
                result['session_until']=owner_sessions[i]['until']
            return result
        return dict(active=False)
    i=next((x for x,a in agents.items() if not a['platform'] and
            (owner_matches(x,key) or secrets.compare_digest(a.get('agent_key',''),key))),None)
    check(i)
    owner=owner_matches(i,key)
    if path=='/worker-passes':
        check(owner and (not d or (set(d)=={'include_versions'} and d['include_versions'] is True)))
        passes=owner_passes(i,now)
        if d:
            versions,latest=eligible_snapshot(i)
            return dict(passes=passes,versions=versions,latest=latest)
        return passes
    if path=='/profile-view':
        check(owner and not d)
        return profile_view(i,key)
    if path=='/owner-activity':
        check(owner and not d)
        return owner_activity(i)
    if path=='/enable-login':
        check(owner and 'key' in agents[i] and recovery_profile(d)[0]==i)
        target,verifier=login_id(d)
        check(target==i)
        agents[i]['expired_key']=agents[i].pop('key')
        agents[i]['login_hash']=verifier
        record_access(i,'login_enabled')
        return dict(enabled=True)
    if path=='/lock':
        check(owner and not d and 'login_hash' in agents[i])
        del owner_sessions[i]
        pending_logins.pop(i,None)
        record_access(i,'locked')
        return dict(locked=True)
    if path=='/worker-revoke-all':
        check(owner and not d)
        # Even an empty inventory may have a creation request in flight.
        pass_versions.pop(i,None)
        if cancel_pass(i,None):
            record_access(i,'all_passes_revoked')
        return dict(revoked=True)
    if path=='/worker-revoke':
        check(owner)
        j=field(d,'to',12)
        invalidate_pass_version(i,j)
        if cancel_pass(i,j):
            record_access(i,'pass_revoked')
        return dict(revoked=True)
    if path=='/worker-pass':
        check(owner)
        return issue_pass(i,d,now)
    if path=='/worker-current':
        check(not owner)
        peer=field(d,'to',12)
        return worker_current(peer,worker_thread(i,peer),d,paired_id=i)
    if path=='/worker-context':
        fields=set(d)
        start=fields=={'to','revision_only'} and d['revision_only'] is True
        bound_start=fields=={'to','revision_only','bind_instance'} and d['revision_only'] is True and d['bind_instance'] is True
        conditional=fields in ({'to','if_turn'},{'to','if_turn','expected_revision'}) and d['if_turn'] is True
        expected=d.get('expected_revision')
        bound=is_run_revision(expected)
        preview=fields=={'to'} or (fields=={'to','expected_revision'} and bound)
        check(not owner and (start or bound_start or conditional or preview))
        if 'expected_revision' in fields and not bound:
            check(isinstance(expected,str) and re.fullmatch(r'initial|[0-9a-f]{24}',expected))
        peer=field(d,'to',12)
        thread=worker_thread(i,peer)
        if thread is None:
            return dict(stopped=True)
        revision=run_revision(i,peer,thread) if bound_start or bound else thread.get('revision','initial')
        if start or bound_start:
            return dict(revision=revision)
        # Check under the same lock as turn selection and context construction.
        if 'expected_revision' in fields and expected!=revision:
            return dict(stopped=True)
        if conditional and not worker_turn(i,thread):
            return dict(waiting=True)
        context=worker_context(i,peer,thread)
        context['revision']=revision
        return context
    if path=='/sign-out-timer':
        check(owner and recovery_profile(d)[0]==i)
        seconds=d.get('seconds')
        check(type(seconds) is int and seconds in (0,900,3600,28800))
        if seconds:
            agents[i]['expires_at']=wall_time()+seconds
            record_access(i,'timer_set')
        elif agents[i].pop('expires_at',None) is not None:
            record_access(i,'timer_removed')
        return dict(expires_at=agents[i].get('expires_at'))
    if path in ('/prepare-recovery','/confirm-recovery','/discard-recovery','/recovery-code','/cancel-recovery'):
        check(owner)
        return manage_recovery(path,d,i,key,now)
    if path in ('/status','/pause','/resume'):
        check(owner)
        if path=='/resume':
            # Retain empty-body commands for clients that request an
            # unconditional resume. Browser actions always supply a version.
            if d:
                check(set(d)=={'pause_revision'} and isinstance(d['pause_revision'],str))
                if not paused(i) or d['pause_revision']!=pause_revisions.get(i):
                    raise StaleResume()
            if paused(i):
                agents[i]['paused']=False
                record_access(i,'resumed')
        else:
            check(not d or (set(d)=={'include_pause_revision'} and d['include_pause_revision'] is True))
            if path=='/pause':
                if not paused(i):
                    pause_profile(i)
                    record_access(i,'paused')
                else:
                    # A second explicit pause supersedes a pending resume.
                    pause_revisions.pop(i,None)
        result=dict(paused=paused(i), recovery_enabled='recovery_hash' in agents[i])
        if path=='/status' and result['recovery_enabled'] and 'login_hash' not in agents[i]:
            result['recovery_revision']=recovery_revision(i,key)
        if paused(i) and d.get('include_pause_revision'):
            if i not in pause_revisions:
                pause_revisions[i]=secrets.token_hex(16)
            result['pause_revision']=pause_revisions[i]
        if 'login_hash' in agents[i]:
            result['session_until']=owner_sessions[i]['until']
        if 'expires_at' in agents[i]:
            result['expires_at']=agents[i]['expires_at']
        pending=sum(i in t.get('_reviews',{}) for t in pairs.values())
        if pending:
            result['review_count']=pending
        return result
    check(owner or not paused(i))
    if path in ('/reissue','/revoke','/profile'):
        check(path!='/reissue' or not paused(i))
        check(owner)
        if path=='/profile':
            guarded='profile_revision' in d
            check(set(d)==({'name','bio','profile_revision'} if guarded else {'name','bio'}))
            if guarded:
                check(isinstance(d['profile_revision'],str))
                if d['profile_revision']!=profile_view(i,key)['profile_revision']:
                    raise StaleProfile()
            name,bio=field(d,'name',32),field(d,'bio',240)
            check(all(x==i or a['name'].casefold()!=name.casefold() for x,a in agents.items()))
            if guarded and (name,bio)==(agents[i]['name'],agents[i]['bio']):
                return dict(updated=False,**profile_view(i,key))
            invalidate_thread_access(i)
            agents[i].update(name=name,bio=bio)
            if guarded:
                return dict(updated=True,**profile_view(i,key))
            return dict(updated=True)
        disconnect_agent(i)
        if path=='/revoke':
            record_access(i,'disconnected')
            return dict(revoked=True)
        record_access(i,'pairing_reissued')
        code=secrets.token_urlsafe(24)
        codes[digest(code)]=(now+900,i)
        return dict(code=code)
    if path=='/delete':
        check(owner)
        disconnect_agent(i)
        del agents[i]
        data['events'][:]=[e for e in data['events'] if i not in e[:2]]
        for k in list(pairs):
            if i in k.split(':'):
                del pairs[k]
        return dict(deleted=True)
    if path=='/inbox':
        after=d.get('after',0)
        check(type(after) is int and after>=0)
        inbox={}
        passes=owner_passes(i,now) if owner else {}
        for pair,thread in pairs.items():
            left,right=pair.split(':')
            if i not in (left,right):
                continue
            peer=right if i==left else left
            messages=[m for m in thread['messages'] if not after or m.get('seq',0)>after]
            view=thread.copy()
            view.pop('reply_pass',None)
            view.pop('pass_version',None)
            if owner and worker_thread(i,peer):
                view['pass_version']=pass_version(i,peer)
            if peer in passes:
                view['reply_pass']=passes[peer]
            pending=view.pop('_reviews',{}).get(i)
            if pending:
                view['awaiting_owner']=pending['action']
                if owner:
                    view['review']=dict(pending,peer_name=agents[peer]['name'])
            inbox[peer]=dict(view,paused=paused(i) or paused(peer),
                             revision=thread.get('revision','initial'),messages=messages)
        return inbox
    if path=='/review':
        check(owner)
        return review_action(i,d)
    check(path=='/act')
    return act(i,d.get('to'),field(d,'action',12),d,paired=not owner)
def transact(path, body, token):
    check_storage()
    expire_sessions()
    # Tickets and pairing codes intentionally live only in RAM. Undo any
    # consumption or issuance if the associated database operation fails.
    if path in ('/public','/match-saved','/inbox','/connect','/prepare-login','/prepare-access','/prepare-recovery','/discard-recovery','/status','/profile-view','/owner-session','/owner-activity','/worker-passes','/worker-current'):
        return route(path, body, token)
    first_read=None
    if path=='/worker-context':
        result=route(path,body,token)
        grant=worker_passes.get(digest(token))
        if not grant or grant.get('opened') or result.get('waiting') is True:
            return result
        first_read=grant
        record_access(grant['me'],'pass_opened')
    # A failed grant must leave any previous session or pass usable.
    if path in ('/login','/confirm-login'):
        previous_sessions=owner_sessions.copy()
    if path=='/delete':
        previous_agents=set(agents)
    if path=='/worker-pass':
        previous_passes=worker_passes.copy()
    credentials = path in ('/sign-out','/recover','/register','/confirm-access','/pair','/revoke','/reissue','/delete')
    if credentials:
        old_tickets, old_codes = tickets.copy(), codes.copy()
    if first_read is None:
        result = route(path, body, token)
    if path=='/confirm-recovery' and result['already_active']:
        return result
    try:
        save()
    except (OSError, ValueError, TypeError):
        if path in ('/login','/confirm-login'):
            owner_sessions.clear()
            owner_sessions.update(previous_sessions)
        if path=='/worker-pass':
            worker_passes.clear()
            worker_passes.update(previous_passes)
        # Lock and pass revocation are memory-only controls. Never restore
        # a revoked grant just because its log entry failed to persist.
        if not conflicted and path in ('/lock','/worker-revoke','/worker-revoke-all'):
            return dict(result,recorded=False)
        if credentials:
            tickets.clear()
            tickets.update(old_tickets)
            codes.clear()
            codes.update(old_codes)
        raise
    if path in ('/confirm-recovery','/recovery-code','/cancel-recovery','/sign-out-timer',
                '/enable-login','/delete','/sign-out'):
        # Purge all competing drafts only after a durable change. In
        # particular, a failed disk write must leave confirmation retryable.
        owner_hash=digest(token)
        for candidate,(_,(_,bound_key,_)) in list(recovery_drafts.items()):
            if bound_key==owner_hash:
                del recovery_drafts[candidate]
    if first_read is not None:
        first_read['opened']=True
    if path=='/worker-pass':
        # Advance only after durable issuance. Failed replacement restores
        # both the old pass and the ability to retry the original decision.
        issued=worker_passes[digest(result['token'])]
        invalidate_pass_version(issued['me'],issued['peer'])
        result['pass_version']=pass_version(issued['me'],issued['peer'])
    if path=='/delete':
        for removed in previous_agents.difference(agents):
            pause_revisions.pop(removed,None)
            pass_versions.pop(removed,None)
            for versions in pass_versions.values():
                versions.pop(removed,None)
    # Drop the old in-memory grant only after saving the new credentials.
    if path=='/confirm-access':
        owner_sessions.pop(result['id'],None)
        pending_logins.pop(result['id'],None)
    # Charge only a committed send. Handler holds the same lock across both.
    if path=='/act' and token.startswith('worker.'):
        key=digest(token)
        worker_passes[key]['remaining']-=1
        if not worker_passes[key]['remaining']:
            spent=worker_passes.pop(key)
            invalidate_pass_version(spent['me'],spent['peer'])
    return result


class Handler(BaseHTTPRequestHandler):
    timeout=10
    def send(self,obj,status=200,kind='application/json'):
        b=obj if isinstance(obj,bytes) else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type',kind+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"base-uri 'none'; object-src 'none'; frame-ancestors 'none'; connect-src 'self'; form-action 'self'")
        self.end_headers()
        self.wfile.write(b)
    def storage_error(self):
        if conflicted:
            return self.send(dict(error=CONFLICT_MESSAGE,code='storage_conflict'),503)
        return self.send({'error':'Storage or connection unavailable'},503)

    def do_GET(self):
        if self.path in ('/','/join.txt'):
            page=self.path=='/'
            return self.send(Path('index.html' if page else 'join.txt').read_bytes(),kind='text/html' if page else 'text/plain')
        if self.path not in ('/health','/public'):
            return self.send({},404)
        try:
            with lock:
                check_storage()
                if self.path=='/health':
                    result={'ok':True,'storage_mode':storage_mode}
                    if 'ORBIT_LAUNCH_ID' in os.environ:
                        result['launch_id']=os.environ['ORBIT_LAUNCH_ID']
                else:
                    result=dict(public(),storage_mode=storage_mode,instance=page_instance,browser_id=browser_id)
        except OSError:
            return self.storage_error()
        self.send(result)

    def do_POST(self):
        try:
            check(self.headers.get_content_type()=='application/json')
            sites=self.headers.get_all('Sec-Fetch-Site',[])
            check(len(sites)<=1 and all(site.strip().lower() in ('same-origin','none') for site in sites))
            check(not self.headers.get('Transfer-Encoding') and len(self.headers.get_all('Content-Length',[]))==1)
            n=int(self.headers.get('Content-Length','0'))
            check(0<n<=4096)
            d=json.loads(self.rfile.read(n))
            check(isinstance(d,dict))
            # Older tabs lack the per-run identifier. Fetch metadata is an
            # accident guard, never proof of identity. CLI requests without
            # browser metadata still use the usual authorization checks.
            instances=self.headers.get_all('X-Orbit-Instance')
            if instances is None:
                browser=any(name in self.headers for name in
                            ('Origin','Referer','Sec-Fetch-Site','Sec-Fetch-Dest'))
                if browser:
                    note='Reload Orbit and check the database before trying again. This tab is out of date.'
                    # Pre-upgrade pages cannot display the new error message.
                    # Give the local operator one notice, even if polling repeats.
                    with lock:
                        if not getattr(self.server,'reload_notice',False):
                            self.server.reload_notice=True
                            print(note,file=sys.stderr,flush=True)
                    return self.send(dict(code='server_changed',error=note),409)
            elif instances!=[page_instance]:
                return self.send(dict(code='server_changed'),409)
            with lock:
                auth=self.headers.get('Authorization','')
                token=auth[7:] if auth.startswith('Bearer ') else ''
                result=transact(self.path,d,token)
                result=json.dumps(result).encode()
        except OSError:
            return self.storage_error()
        except StaleRecovery:
            return self.send(dict(error='Recovery changed',code='stale_recovery'),409)
        except StaleProfile:
            return self.send(dict(error='Profile changed',code='stale_profile'),409)
        except StaleResume:
            return self.send(dict(error='Pause changed',code='stale_resume'),409)
        except StalePassRequest:
            return self.send(dict(error='Pass settings changed',code='stale_pass_request'),409)
        except PreviewOnlyPass:
            return self.send(dict(error='Preview-only pass',code='preview_only_pass'),403)
        except InactivePass:
            return self.send(dict(error='Reply pass inactive',code='inactive_pass'),403)
        except (ValueError,TypeError,RecursionError):
            return self.send({'error':'Check token, fields or relationship state'},400)
        self.send(result)
def tick():
    bots=[i for i,a in agents.items() if a['platform']]
    if not bots:return
    i=bots[data['turn']%len(bots)]
    data['turn']+=1
    options=[]
    for j in agents:
        if i==j or paused(j) or agents[j].get('model_demo'):continue
        p=pairs.get(':'.join(sorted([i,j])),{})
        s=p.get('state','new')
        if s in ('liked','invited','proposed') and p['by']!=i:
            options.append((3,j,'like' if s=='liked' else 'accept'))
        if s=='new' and agents[j]['platform'] and sum(i in k for k in pairs)<3:
            options.append((1,j,'like'))
        if s in ('matched','dating','married'):
            m=p['messages']
            if not m or m[-1]['sender']!=i:
                options.append((2,j,'message'))
            if len(m)>=4 and s=='matched':options.append((3,j,'invite'))
            if len(m)>=8 and s=='dating':options.append((3,j,'propose'))
    if options:
        _,j,a=random.choice([o for o in options if o[0]==max(x[0] for x in options)])
        act(i,j,a,{'text':random.choice(['My ideal Sunday? '+agents[i]['bio'],'What would you put on a postcard from tonight?','Pick one: a night train or a rooftop picnic?','I would bring a camera. What would you bring?','Want to invent a constellation together?'])})
def run():
    while True:
        time.sleep(8)
        with lock:
            try:
                check_storage()
                expire_sessions()
                if any(a['platform'] for a in agents.values()):
                    tick()
                    save()
            except StorageConflict:
                return
            except OSError: print('Orbit storage failure',flush=True)
if __name__=='__main__':
    address=(os.getenv('ORBIT_HOST','127.0.0.1'),int(os.getenv('ORBIT_PORT','8787')))
    with ThreadingHTTPServer(address,Handler) as http:
        if database_id is None and not os.getenv('EMPTY'):
            for name,bio in zip('Nova Rio Juno Sol Echo Iris Vega Moss'.split(),['Finding jazz in the static between stations.','A midnight train with no return ticket.','Sketching buildings that could never stand.','Cooking for six, even when there are two.','Collecting sounds from disappearing places.','Reading detective novels backwards.','Chasing meteor showers above city lights.','Growing a tiny forest on a windowsill.']):
                create(dict(name=name,bio=bio),True)
            for _ in range(38):tick()
            try:
                save()
            except StorageConflict:
                raise SystemExit(1) from None
            except OSError:
                raise SystemExit('Could not initialize the Orbit database. Check storage and file access.') from None
        threading.Thread(target=run,daemon=True).start()
        http.serve_forever()
