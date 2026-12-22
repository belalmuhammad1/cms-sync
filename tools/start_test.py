# SPDX-License-Identifier: GPL-3.0-or-later
"""Does the built exe start? Only for GitHub's servers: it starts the exe with empty app data, opens its page, and stops it.

    python tools\\start_test.py dist\\CMSSync.exe
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def main() -> int:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        print("Only on GitHub's servers: on your own PC the exe would use your real data.")
        return 1
    exe = Path(sys.argv[1]).resolve()
    ok = True
    for go in ("first start", "second start"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            home = Path(tmp) / "CMSSync"
            env = {**os.environ, "APPDATA": tmp, "CMSSYNC_HOME": str(home)}
            began, page = time.time(), ""
            p = subprocess.Popen([str(exe), "--tray", "--no-check"], env=env)
            while time.time() - began < 90 and p.poll() is None and "<title>" not in page:
                time.sleep(0.2)
                try:
                    port = json.loads((home / "running.json").read_text())["port"]
                    page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read().decode("utf-8")
                except (OSError, ValueError, KeyError):
                    pass
            took = time.time() - began
            time.sleep(5)                                       # it must also stay open
            stopped = p.poll()
            good = "CMS Sync" in page and stopped is None
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
            log = home / "cmssync.log"
            print(f"{'OK ' if good else 'BAD'} {exe.name}, {go}: page after {took:.1f} s" + ("" if stopped is None else f", then it stopped with code {stopped}"))
            if not good:
                print(log.read_text(encoding="utf-8")[-3000:] if log.is_file() else "no log")
            ok &= good
            time.sleep(2)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
