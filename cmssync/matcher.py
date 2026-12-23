# SPDX-License-Identifier: GPL-3.0-or-later
"""Custom rules of the kind "regex", tried in a process of their own that is stopped when a rule takes too long.

From the student's point of view: a rule like (a+)+$ can need years for one title. Python can't interrupt that, and
the whole app would hang. Here only the helper process hangs, and it's stopped after a second.
"""
from __future__ import annotations

import faulthandler
import json
import os
import re
import secrets
import subprocess
import threading
import time

from . import shortcuts
from .errors import Said

LIMIT = 1.0             # seconds for one title
START = 20.0            # seconds for the helper to start (a slow PC, an antivirus program)
IDLE = 60.0             # the helper goes away by itself after this
SLOW_FOR = 600.0        # a rule that was too slow isn't tried again for this long
KEEP = 50_000           # answers remembered
# titles that make the usual slow rules show themselves before a real one does
PROBES = tuple(c * 60 + "!" for c in ("a", "1", " ", "a ", "a1"))


class RuleError(Said):
    """A custom rule that can't be tried; the text is for the student."""


class TooSlow(RuleError):
    pass


_lock = threading.Lock()
_helper: dict = {"proc": None, "conn": None, "pid": 0}
_known: dict[tuple[str, str], list | None] = {}
_slow: dict[str, float] = {}


def search(pattern: str, title: str) -> list | None:
    """The captured parts if the rule fits the title, None if it doesn't (or isn't a valid regex)."""
    key = (pattern, title)
    if key in _known:
        return _known[key]
    with _lock:
        if key in _known:
            return _known[key]
        if time.monotonic() - _slow.get(pattern, float("-inf")) < SLOW_FOR:
            raise TooSlow("takes too long")
        for _ in range(2):                      # twice: the first time the PC may just have been busy
            try:
                found = _ask(pattern, title)
                break
            except TimeoutError:
                _stop()
        else:
            _slow[pattern] = time.monotonic()
            raise TooSlow("takes too long")
        if len(_known) >= KEEP:
            _known.clear()
        _known[key] = found
        return found


def stop():
    """The app quits."""
    got = _lock.acquire(timeout=3)              # a rule that hangs right now doesn't hold up quitting
    _stop()
    if got:
        _lock.release()


# ---------------------------------------------------------------- the app's side

def _ask(pattern: str, title: str) -> list | None:
    question = json.dumps([pattern, title]).encode()
    for fresh in (False, True):
        conn = _helper["conn"] or _start()
        try:
            conn.send_bytes(question)
            if not conn.poll(LIMIT):
                raise TimeoutError
            return json.loads(conn.recv_bytes())
        except TimeoutError:
            raise
        except (EOFError, OSError) as e:   # it had just gone away by itself: a new one
            _stop()
            if fresh:
                print(f"[rules] the helper stopped: {type(e).__name__}: {e}")
    raise RuleError("can't be tried right now")


def _start():
    from multiprocessing.connection import Listener
    key = secrets.token_bytes(32)
    exe, args, cwd, _ = shortcuts.target()
    try:
        with Listener(authkey=key) as door:             # a named pipe only this PC can reach, with a key
            proc = subprocess.Popen([exe, *([args.strip('"')] if args else []), "--match", str(door.address)], cwd=cwd, close_fds=True,
                                    env={**os.environ, "CMSSYNC_MATCH_KEY": key.hex()}, creationflags=0x08000000 if os.name == "nt" else 0)
            _helper["proc"] = proc
            conn = _accept(door, proc)
            _helper.update(conn=conn, pid=json.loads(conn.recv_bytes()))
            return conn
    except (OSError, EOFError, ValueError) as e:
        print(f"[rules] the helper didn't start: {type(e).__name__}: {e}")
        _stop()
        raise RuleError("can't be tried right now") from None


def _accept(door, proc):
    """Wait for the helper to call, but not for ever."""
    got: dict = {}

    def wait():
        try:
            got["conn"] = door.accept()
        except Exception as e:
            got["error"] = e

    t = threading.Thread(target=wait, daemon=True)
    t.start()
    t.join(START)
    if "conn" not in got:
        raise OSError(f"no call from it ({got.get('error') or 'waited too long'}, code {proc.poll()})")
    return got["conn"]


def _stop():
    proc, conn, pid = _helper["proc"], _helper["conn"], _helper["pid"]
    _helper.update(proc=None, conn=None, pid=0)
    if conn:
        conn.close()
    if proc and proc.poll() is None:
        if pid and pid != proc.pid:             # .venv\Scripts\pythonw.exe starts the real one
            try:
                os.kill(pid, 9)
            except OSError:
                pass
        proc.kill()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            pass


# ---------------------------------------------------------------- the helper's side

def helper_main(address: str) -> int:
    from multiprocessing.connection import Client
    conn = Client(address, authkey=bytes.fromhex(os.environ.pop("CMSSYNC_MATCH_KEY", "")))
    conn.send_bytes(json.dumps(os.getpid()).encode())
    nowhere = open(os.devnull, "w")
    try:
        while conn.poll(IDLE):
            pattern, title = json.loads(conn.recv_bytes())
            # should the app be gone while a rule hangs: this ends the helper all the same, also in the middle of a search
            faulthandler.dump_traceback_later(LIMIT * 5, exit=True, file=nowhere)
            try:
                m = re.search(pattern, title, re.I)
                found = [g or "" for g in m.groups()] if m else None
            except (re.error, RecursionError, OverflowError):
                found = None
            faulthandler.cancel_dump_traceback_later()
            conn.send_bytes(json.dumps(found).encode())
    except (EOFError, OSError):                 # the app is gone
        pass
    return 0
