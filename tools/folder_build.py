# SPDX-License-Identifier: GPL-3.0-or-later
"""An option, not what's released: CMS Sync as a folder (CMSSync.exe and its files) instead of one exe that unpacks itself.
The settings are those in build.bat. Makes dist\\CMSSync-folder.zip.

    .venv\\Scripts\\python tools\\folder_build.py
"""
import re
import shlex
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import check_build  # noqa: E402
from PyInstaller.archive.readers import CArchiveReader  # noqa: E402
import release_zip  # noqa: E402
import version_info  # noqa: E402

OUT = ROOT / "dist" / "folder"
unix = lambda b: b.replace(b"\r\n", b"\n")


def settings() -> list[str]:
    text = re.search(r"-m PyInstaller (.*?main\.py)", (ROOT / "build.bat").read_text(encoding="utf-8"), re.S)[1]
    words = [w.strip('"') for w in shlex.split(text.replace("^", " "), posix=False)]
    return ["--onedir" if w == "--onefile" else w for w in words]


def main() -> int:
    subprocess.run([sys.executable, "-m", "PyInstaller", "--distpath", str(OUT), "--workpath", str(ROOT / "build" / "folder"),
                    "--specpath", str(ROOT), *settings()], cwd=ROOT, check=True)
    app = OUT / "CMSSync"
    files = {p.relative_to(app).as_posix(): p for p in app.rglob("*") if p.is_file()}
    want = {"_internal/" + p.relative_to(ROOT).as_posix(): p for p in (ROOT / "cmssync/static").rglob("*") if p.is_file()}
    wrong = [n for n, p in want.items() if n not in files or unix(files[n].read_bytes()) != unix(p.read_bytes())]
    private = [n for n in files if check_build.PRIVATE_FILE.search(n)]
    texts, numbers = check_build.details(app / "CMSSync.exe")
    exe = CArchiveReader(str(app / "CMSSync.exe"))
    bad = check_build.unwanted([*files, *exe.open_embedded_archive(next(n for n in exe.toc if n.lower().startswith("pyz"))).toc])
    if wrong or private or bad or texts != version_info.TEXTS or numbers != [version_info.NUMBERS] * 2:
        print("BAD the folder:", wrong, private, bad, texts, numbers)
        return 1
    pack = ROOT / "dist" / "CMSSync-folder.zip"
    with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED) as z:
        for n, p in sorted(files.items()):
            z.write(p, "CMSSync/" + n)
        for f in release_zip.FILES:
            z.writestr("CMSSync/" + Path(f).name, unix((ROOT / f).read_bytes()).replace(b"\n", b"\r\n"))
    print(f"OK  {len(files)} files, {sum(p.stat().st_size for p in files.values()):,} bytes; zip {pack.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
