# SPDX-License-Identifier: GPL-3.0-or-later
"""When something fails: plain words for the page, the technical text for the log. The log keeps no whole paths."""
from __future__ import annotations

import errno
import re
import sqlite3
import traceback
from pathlib import Path

import requests
from starlette.exceptions import HTTPException

FOLDERS = re.compile(r"\b[A-Za-z]:[\\/](?:[^\"'<>|:*?\r\n]*[\\/])?")


def short(text: str) -> str:
    """Without the folders of a path: they can have someone's name in them."""
    return FOLDERS.sub(lambda m: "…\\", text)


class Said(Exception):
    """A problem described in our own words. Only `text` goes to the page, never what Python makes of an error."""

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.text = text


class Refused(Said, RuntimeError):
    """Something the app can't do right now, and why."""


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
    """What the page says about it. The whole error goes in the log."""
    if isinstance(e, HTTPException):                            # an answer server.py already wrote
        return e.detail
    if isinstance(e, Said):
        return e.text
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
    print("".join(traceback.format_exception(e)))
    return "Something unexpected went wrong. The details are in the app's log (cmssync.log)."
