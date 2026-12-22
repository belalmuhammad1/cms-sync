# SPDX-License-Identifier: GPL-3.0-or-later
"""Compiles PyInstaller's bootloader (the small program that unpacks and starts the exe) instead of using the ready-made one.
The ready-made one is the same in every PyInstaller app, also in malware, so antivirus programs suspect it more.

    .venv\\Scripts\\python tools\\bootloader.py        needs Microsoft's C++ build tools (GitHub's servers have them)

The source is PyInstaller's own, in the version of requirements-lock.txt and checked against the SHA-256 there.
"""
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

import pefile
import PyInstaller

ROOT = Path(__file__).resolve().parent.parent
NOTE = ROOT / "build" / "bootloader.json"                       # for tools/check_build.py
KIND = "Windows-64bit-intel"
EXES = ["run.exe", "runw.exe"]


def code(exe) -> str:
    """The SHA-256 of a program's own code. Icon, version and packed files don't change it."""
    pe = pefile.PE(str(exe), fast_load=True)
    try:
        return hashlib.sha256(next(s for s in pe.sections if s.Name.rstrip(b"\0") == b".text").get_data()).hexdigest()
    finally:
        pe.close()


def main() -> int:
    m = re.search(r"^# source of pyinstaller==(\S+): sha256:([0-9a-f]{64})$", (ROOT / "requirements-lock.txt").read_text(encoding="utf-8"), re.M)
    if not m or m[1] != PyInstaller.__version__:
        print(f"requirements-lock.txt has no source for PyInstaller {PyInstaller.__version__}. Run tools/lock.py.")
        return 1
    with urllib.request.urlopen(f"https://pypi.org/pypi/pyinstaller/{m[1]}/json", timeout=60) as r:
        url = next(u["url"] for u in json.load(r)["urls"] if u["packagetype"] == "sdist")
    with urllib.request.urlopen(url, timeout=120) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != m[2]:
        print("The downloaded source isn't the one in requirements-lock.txt. Stopped.")
        return 1
    mine = Path(PyInstaller.__file__).parent / "bootloader" / KIND
    before = {n: code(mine / n) for n in EXES}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            t.extractall(tmp, filter="data")
        src = Path(tmp) / f"pyinstaller-{m[1]}"
        made = src / "PyInstaller" / "bootloader" / KIND
        shutil.rmtree(made, ignore_errors=True)                 # the ready-made ones: only what we compile may be left
        subprocess.run([sys.executable, "./waf", "configure", "all"], cwd=src / "bootloader", check=True)
        for n in EXES:
            shutil.copyfile(made / n, mine / n)
    after = {n: code(mine / n) for n in EXES}
    if any(after[n] == before[n] for n in EXES):
        print("The bootloader is still the ready-made one.")
        return 1
    NOTE.parent.mkdir(exist_ok=True)
    NOTE.write_text(json.dumps({"ready-made": before["runw.exe"], "ours": after["runw.exe"]}), encoding="utf-8")
    print(f"compiled the bootloader of PyInstaller {m[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
