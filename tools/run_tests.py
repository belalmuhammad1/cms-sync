# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs every test suite, a few at a time, each fake CMS on its own port. Exit code 1 if anything fails.

    .venv\\Scripts\\python tools\\run_tests.py
"""
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CMS = {9100: ["e2e", "e2e_folders"], 9102: ["e2e_setup"], 9103: ["e2e_help"], 9104: ["e2e_uninstall"]}        # e2e_semesters starts its own on 9101
LIMIT = 600     # seconds for one suite


def run(name: str, env: dict) -> tuple[str, bool, float, str]:
    start = time.time()
    try:
        r = subprocess.run([sys.executable, f"tests/{name}.py"], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=LIMIT)
        out, code = r.stdout.decode("utf-8", "replace"), r.returncode
    except subprocess.TimeoutExpired as e:
        out, code = (e.stdout or b"").decode("utf-8", "replace") + f"\nstopped after {LIMIT} seconds", 1
    good = code == 0 and "ALL GOOD" in out and not any(x.startswith("BAD") for x in out.splitlines())
    print(f"{'OK  ' if good else 'BAD '}{name} ({time.time() - start:.0f} s)", flush=True)
    return name, good, time.time() - start, out


def group(names: list[str], port: int = 0) -> list:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    if not port:
        return [run(n, env) for n in names]
    env["FAKE_CMS_PORT"] = str(port)
    cms = subprocess.Popen([sys.executable, "tests/fake_cms.py", str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        return [run(n, env) for n in names]
    finally:        # python.exe in .venv starts the real one, so take the tree
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(cms.pid)], capture_output=True)


def main() -> int:
    names = sorted(p.stem for p in (ROOT / "tests").glob("e2e*.py"))
    with_cms = {n for g in CMS.values() for n in g}
    with ThreadPoolExecutor(max(4, (os.cpu_count() or 4) * 3 // 4)) as pool:
        jobs = [pool.submit(group, g, port) for port, g in CMS.items()] + [pool.submit(group, [n]) for n in names if n not in with_cms]
        done = [r for j in jobs for r in j.result()]
    failed = [r for r in done if not r[1]]
    for name, _, _, out in failed:
        print(f"\n===== {name} =====\n{out[-12000:]}")
    print(f"\n{len(done) - len(failed)} of {len(names)} suites passed")
    return 1 if failed or len(done) != len(names) else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
