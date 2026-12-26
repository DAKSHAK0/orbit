"""One loopback request with a deadline shared by connect, headers and body."""
import argparse
from contextlib import closing
from http.client import HTTPConnection, HTTPException
import socket
from threading import Event, Thread, Timer
from time import monotonic
from urllib.error import HTTPError

DEFAULT_TIMEOUT=60
PATH='/v1/chat/completions'


class ModelTimeout(TimeoutError):
    """No complete model response within the selected time budget."""


def timeout_seconds(value):
    seconds=float(value)
    if not 0.1<=seconds<=600:
        raise argparse.ArgumentTypeError('Use 0.1 to 600 seconds')
    return seconds


def add_timeout(parser):
    parser.add_argument('--model-timeout',type=timeout_seconds,default=DEFAULT_TIMEOUT,
                        metavar='SECONDS',help='Total time per local model request (0.1–600 seconds, default 60).')


def read_response(response):
    raw=response.read(65537)
    if len(raw)>65536 or response.status!=200:
        raise ValueError('Invalid model response')
    if getattr(response,'length',None) not in (None,0):
        raise HTTPException('Incomplete model response')
    return raw


def interrupt(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        # The peer may have closed the connection just before expiry.
        pass


class ModelCancelled(Exception):
    """The current turn could no longer be confirmed by Orbit."""


def monitor_turn(check,guard,deadline,done,cancelled):
    while not done.wait(0.5):
        remaining=deadline-monotonic()
        if remaining<=0:
            return
        # A watchdog exception must never silently disable the check.
        try:
            if check(min(0.5,remaining)) is True:
                continue
        except Exception:
            pass
        cancelled.set()
        interrupt(guard)
        return


def local_response(port,payload,timeout=DEFAULT_TIMEOUT,*,still_current=None):
    return loopback_post(port,PATH,payload,timeout,still_current=still_current)


def loopback_post(port,path,payload,timeout,*,headers=None,still_current=None):
    if type(port) is not int or not 1<=port<=65535:
        raise ValueError('Invalid local port')
    if type(timeout) not in (int,float) or not 0<timeout<=600:
        raise ValueError('Invalid model timeout')
    deadline=monotonic()+timeout
    done,cancelled=Event(),Event()
    # No proxies, redirects or retries. A socket timeout alone
    # can reset on every read, including during HTTP header parsing.
    try:
        with closing(HTTPConnection('127.0.0.1',port,timeout=timeout)) as conn:
            conn.connect()
            # HTTPConnection can drop its own reference before the body has
            # finished. Keep a duplicate handle only for this request.
            with conn.sock.dup() as guard:
                remaining=deadline-monotonic()
                if remaining<=0:
                    raise ModelTimeout()
                timer=Timer(remaining,interrupt,args=(guard,))
                timer.name='Orbit model deadline'
                monitor=None
                timer.start()
                try:
                    if still_current is not None:
                        watcher=Thread(target=monitor_turn,name='Orbit turn check',
                                       args=(still_current,guard,deadline,done,cancelled))
                        watcher.start()
                        monitor=watcher
                    conn.request('POST',path,body=payload,headers={
                        'Content-Type':'application/json','Connection':'close',**(headers or {})})
                    with conn.getresponse() as response:
                        if response.status!=200:
                            raise HTTPError(f'http://127.0.0.1:{port}{path}',
                                            response.status,'Local request rejected',{},None)
                        raw=read_response(response)
                finally:
                    done.set()
                    timer.cancel()
                    timer.join()
                    if monitor is not None:
                        monitor.join()
                    # A shutdown can also return complete-looking JSON with EOF.
                    if cancelled.is_set() and monotonic()<deadline:
                        raise ModelCancelled() from None
    except (OSError,HTTPException,ValueError) as error:
        if isinstance(error,TimeoutError) or monotonic()>=deadline:
            raise ModelTimeout() from None
        raise
    # Shutdown can look like a successful EOF on close-delimited responses.
    if monotonic()>=deadline:
        raise ModelTimeout()
    return raw
