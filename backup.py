"""Private, point-in-time Orbit snapshots. Only restore trusted local files."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
from contextlib import suppress

from orbit_store import FORMAT, history, require, unique


def encode(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def checksum(value):
    return hashlib.sha256(encode(value)).hexdigest()


def read(path):
    return json.loads(path.read_bytes(),object_pairs_hook=unique)


def write_new(path,value):
    """Publish a complete private file exclusively. Never replace a destination."""
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            out.write(encode(value))
            out.flush()
            os.fsync(out.fileno())
        os.link(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def create(database,path):
    # Server commits replace the whole file. Read a single committed version.
    snapshot=history(read(database))
    write_new(path,dict(format=FORMAT,history=snapshot,sha256=checksum(snapshot)))
    return snapshot


def inspect(path):
    obj=read(path)
    require(set(obj)=={'format','history','sha256'} and obj['format']==FORMAT)
    payload=obj['history']
    require(checksum(payload)==obj['sha256'])
    clean=history(payload)
    require(encode(clean)==encode(payload))
    return clean


def verifier(token):
    return hashlib.sha256(token.encode()).hexdigest()


def rebuild(snapshot):
    # New IDs also keep a restored copy from removing remembered keys for the
    # original database when opened on the same local browser origin.
    mapping, agents, pairs, recovery, demos = {}, {}, {}, [], []
    for old,profile in snapshot['agents'].items():
        i=secrets.token_hex(6)
        while i in agents or i in snapshot['agents']:
            i=secrets.token_hex(6)
        mapping[old]=i
        a=agents[i]=dict(profile)
        if a['platform']:
            continue
        a['paused']=True
        if a.get('model_demo'):
            owner,agent=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
            a.update(key=verifier(owner),agent_key=verifier(agent))
            demos.append(dict(id=i,name=a['name'],owner_token=owner,token=agent))
        else:
            code='orbit1-'+i+'-'+secrets.token_urlsafe(32)
            a['recovery_hash']=verifier(code)
            recovery.append(dict(id=i,name=a['name'],code=code))
    for key,t in snapshot['pairs'].items():
        new_key=':'.join(sorted(mapping[i] for i in key.split(':')))
        pairs[new_key]=dict(state=t['state'],by=mapping[t['by']],revision=secrets.token_hex(12),
            messages=[dict(m,sender=mapping[m['sender']]) for m in t['messages']],
            relationship_history=[dict(h,by=mapping[h['by']]) for h in t['relationship_history']])
    events=[[mapping[i],mapping[j],s,at] for i,j,s,at in snapshot['events']]
    db=dict(agents=agents,pairs=pairs,events=events,seq=snapshot['seq'],turn=snapshot['turn'],
            restored_from=FORMAT)
    history(db)
    return db,recovery,demos


def restore(path,destination):
    snapshot=inspect(path)
    db,recovery,demos=rebuild(snapshot)
    destination.mkdir(mode=0o700)
    written=[]
    try:
        # Publish the database last. A partial restore cannot be launched.
        for name,value in [('owner-codes.json',recovery),('demo-credentials.json',demos),('orbit.json',db)]:
            if value:
                target=destination/name
                write_new(target,value)
                written.append(target)
    except BaseException:
        for target in reversed(written):
            with suppress(OSError):
                target.unlink()
        with suppress(OSError):
            destination.rmdir()
        raise
    return snapshot


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    save=commands.add_parser('create')
    save.add_argument('snapshot',type=Path)
    save.add_argument('--database',type=Path,default=Path(__file__).resolve().with_name('orbit.json'))
    commands.add_parser('check').add_argument('snapshot',type=Path)
    load=commands.add_parser('restore')
    load.add_argument('snapshot',type=Path)
    load.add_argument('destination',type=Path)
    args=parser.parse_args()
    try:
        if args.command=='create':
            data=create(args.database,args.snapshot)
            print('Private plaintext snapshot created. Store it securely.')
        elif args.command=='check':
            data=inspect(args.snapshot)
            print('Snapshot format, history and checksum passed.')
        else:
            data=restore(args.snapshot,args.destination)
            print('Restored to a new directory. Keep the new access files private.')
            print('Owner and model profiles are paused. Scripted characters remain automatic.')
    except FileExistsError:
        parser.exit(1,'Destination exists. Choose an unused name.\n')
    except OSError:
        parser.exit(1,'File operation failed. Check paths, permissions, disk space and hard-link support.\n')
    except (ValueError,KeyError,TypeError,AttributeError,RecursionError):
        parser.exit(1,'Invalid, damaged or unsupported Orbit data.\n')
    print(f"{len(data['agents'])} profiles, {len(data['pairs'])} threads, "
          f"{sum(len(t['messages']) for t in data['pairs'].values())} saved messages.")


if __name__=='__main__':
    main()
