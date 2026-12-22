# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes requirements-lock.txt: the exact packages in .venv, with their SHA-256s, for the build on GitHub.

    .venv\\Scripts\\python tools\\lock.py       after updating a package, once the app works with it
"""
import importlib.metadata as md
import json
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEAD = "# Made by tools/lock.py for the build on GitHub (Windows, Python {}). Don't edit it by hand.\n"


def main() -> int:
    have = sorted((f"{d.metadata['Name']}=={d.version}" for d in md.distributions() if d.metadata["Name"].lower() != "pip"), key=str.lower)
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.json"
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--dry-run", "--ignore-installed", "--no-deps", "--report", str(report), *have], check=True)
        got = json.loads(report.read_text(encoding="utf-8"))["install"]
    line = {x["metadata"]["name"].lower(): f"{x['metadata']['name']}=={x['metadata']['version']} --hash=sha256:{x['download_info']['archive_info']['hashes']['sha256']}\n" for x in got}
    assert len(line) == len(have), "pip didn't find every package"
    head = HEAD.format(sys.version.split()[0])
    pyi = md.version("pyinstaller")                 # its source too: tools/bootloader.py compiles a part of it
    with urllib.request.urlopen(f"https://pypi.org/pypi/pyinstaller/{pyi}/json", timeout=60) as r:
        source = next(u["digests"]["sha256"] for u in json.load(r)["urls"] if u["packagetype"] == "sdist")
    (ROOT / "requirements-lock.txt").write_text(head + f"# source of pyinstaller=={pyi}: sha256:{source}\n" + "".join(line[n] for n in sorted(line)), encoding="utf-8", newline="\n")
    # one package comes as source only; this is what builds it, so it has to be there first
    (ROOT / "requirements-lock-first.txt").write_text(head + line["setuptools"], encoding="utf-8", newline="\n")
    print(f"wrote {len(line)} packages; not a ready-made wheel:", [x["metadata"]["name"] for x in got if not x["download_info"]["url"].endswith(".whl")])
    return 0


if __name__ == "__main__":
    sys.exit(main())
