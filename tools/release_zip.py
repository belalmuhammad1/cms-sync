# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes the release zip, CMSSync.zip, next to the exe: the app, how to start, and the licences.
No version in its name: the README links to the newest release's CMSSync.zip.

    .venv\\Scripts\\python tools\\release_zip.py [dist\\CMSSync.exe]
"""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import notices  # noqa: E402

FILES = ["tools/READ ME.txt", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"]


def main() -> int:
    exe = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "dist" / "CMSSync.exe").resolve()
    if notices.check(str(exe)):
        print("Add those to tools/notices.py first.")
        return 1
    out = exe.parent / "CMSSync.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(exe, exe.name)
        for f in FILES:
            name = Path(f).name
            data = (ROOT / f).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")      # for Notepad
            z.writestr(name, data)
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
