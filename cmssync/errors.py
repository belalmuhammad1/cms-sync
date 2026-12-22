# SPDX-License-Identifier: GPL-3.0-or-later
"""When something fails: plain words for the page, the technical text for the log. The log keeps no whole paths."""
from __future__ import annotations

import errno
import re
import sqlite3
from pathlib import Path

import requests

FOLDERS = re.compile(r"\b[A-Za-z]:[\\/](?:[^\"'<>|:*?\r\n]*[\\/])?")


def short(text: str) -> str:
    """Without the folders of a path: they can have someone's name in them."""
    return FOLDERS.sub(lambda m: "…\\", text)


class Log:
    """The log file, for print() and Python's own error texts."""

    def __init__(self, file):
        self.file = file

    def write(self, text: str) -> int:
        self.file.write(short(text))
        return len(text)

    def __getattr__(self, name):
        return getattr(self.file, name)


def plain(e: BaseException) -> str:
    if hasattr(e, "detail"):                                    # an answer server.py already wrote
        return str(e.detail)
    if type(e) is RuntimeError or type(e).__module__.startswith("cmssync"):     # our own words
        return str(e)
    print(f"[error] {type(e).__name__}: {e}")
    if isinstance(e, requests.HTTPError) and e.response is not None:
        return f"The CMS answered with an error ({e.response.status_code}). Try again later."
    if isinstance(e, requests.RequestException):
        return "The CMS didn't answer. Check your internet connection and try again."
    if isinstance(e, sqlite3.Error):
        return "The app's database couldn't be read or written."
    if isinstance(e, OSError):
        name = f"“{Path(str(e.filename)).name}”" if e.filename else "a file"
        if e.errno == errno.ENOSPC or getattr(e, "winerror", None) == 112:
            return "The disk is full."
        if isinstance(e, PermissionError):
            return f"Windows didn't allow it. Maybe {name} is open in another program."
        if isinstance(e, FileNotFoundError):
            return f"Windows couldn't find {name}."
        return f"Windows couldn't read or write {name}."
    return "Something unexpected went wrong. The details are in the app's log (cmssync.log)."
