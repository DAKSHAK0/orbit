"""Open Orbit only after the specific server we started answers on loopback."""
from contextlib import contextmanager
import argparse
from http.client import HTTPException
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler
import webbrowser

from client import NoRedirect
from orbit_store import MISSING_DB_EXIT, MISSING_DB_MESSAGE


STORAGE_LABELS={'new':'New database', 'existing':'Existing database', 'restored':'Restored copy'}


def check_health(base, launch_id):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(base + '/health', timeout=1) as response:
            raw = response.read(1025)
            if response.status != 200 or len(raw) > 1024:
                return False
            info=json.loads(raw)
            if (isinstance(info,dict) and set(info)=={'ok','launch_id','storage_mode'}
                    and info['ok'] is True and info['launch_id']==launch_id
                    and isinstance(info['storage_mode'],str) and info['storage_mode'] in STORAGE_LABELS):
                return info['storage_mode']
            return False
    except HTTPError as exc:
        exc.close()
        return False
    except (ValueError, HTTPException, RecursionError):
        return False


@contextmanager
def running(folder, port=8787, timeout=10, restored=None, *, data_dir=None, announce=None):
    base = f'http://127.0.0.1:{port}'
    if not all((folder / name).is_file() for name in ('server.py', 'orbit_store.py', 'index.html', 'join.txt')):
        raise RuntimeError('Extract the complete Orbit folder before starting.')
    env = {k:v for k,v in os.environ.items() if not k.startswith('ORBIT_')}
    launch_id = secrets.token_hex(16)
    env.update(ORBIT_LAUNCH_ID=launch_id, ORBIT_PORT=str(port))
    if restored is not None and data_dir is not None:
        raise RuntimeError('Choose one database directory.')
    if data_dir is not None:
        database=data_dir.resolve()/'orbit.json'
        if not database.is_file() or database.is_symlink():
            raise RuntimeError('Choose an existing Orbit directory with a regular orbit.json file.')
        env.update(ORBIT_DB=str(database), ORBIT_EXISTING_DB='1')
    if restored is not None:
        database=restored.resolve()/'orbit.json'
        if not database.is_file() or database.is_symlink():
            raise RuntimeError('No restored orbit.json found. Check the restore directory.')
        env.update(ORBIT_DB=str(database), ORBIT_REQUIRE_DB='1')
    with subprocess.Popen([sys.executable, 'server.py'], cwd=folder, env=env) as proc:
        try:
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                status = proc.poll()
                if status == MISSING_DB_EXIT:
                    raise RuntimeError(MISSING_DB_MESSAGE)
                if status is not None:
                    raise RuntimeError(f'Orbit stopped. Check port {port} and orbit.json.')
                try:
                    ready = check_health(base, launch_id)
                except OSError:
                    time.sleep(0.1)
                    continue
                if not ready or proc.poll() is not None:
                    raise RuntimeError(f'Could not confirm this Orbit server on port {port}. Close other instances.')
                expected='restored' if restored is not None else 'existing' if data_dir is not None else None
                if expected and ready!=expected:
                    raise RuntimeError('The server opened a different database mode. Check the selected folder.')
                if announce:
                    announce(STORAGE_LABELS[ready])
                yield base, proc
                return
            raise RuntimeError('Orbit startup timed out.')
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    location=parser.add_mutually_exclusive_group()
    location.add_argument('--data-dir',type=Path,help='Open orbit.json in an existing installation directory.')
    location.add_argument('--restored',type=Path,help='Use the database in this restore directory.')
    args=parser.parse_args()
    try:
        with running(Path(__file__).resolve().parent, restored=args.restored,
                     data_dir=args.data_dir, announce=lambda label: print(label,flush=True)) as (base, proc):
            print('Orbit running at', base, '— press Ctrl+C to stop.', flush=True)
            if not webbrowser.open(base):
                print('Open the address above in a browser on this computer.')
            return proc.wait()
    except KeyboardInterrupt:
        return 0
    except (OSError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
