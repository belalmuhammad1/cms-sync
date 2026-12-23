# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks CMSSync.exe and the release zip without running them, and prints their SHA-256s. Exit code 1 if something is wrong.

    .venv\\Scripts\\python tools\\check_build.py [dist\\CMSSync.exe]

On a PC where the app is used, it also looks for that person's own CMS login, name, folders and courses.
It never prints them, only what kind of thing was found and where.
"""
import getpass
import hashlib
import json
import os
import re
import struct
import sys
import zipfile
from pathlib import Path

import pefile
from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from cmssync import version  # noqa: E402
import bootloader  # noqa: E402
import version_info  # noqa: E402

LOOSE = ["CHANGELOG.md", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"]
ZIPPED = ["CMSSync.exe", "READ ME.txt", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"]
PRIVATE_FILE = re.compile(r"(?i)private|\.real\.|\.db(-|$)|settings\.json|running\.json|\.log$|reports|_bak|\.env|sample_course|fake_cms|e2e_|CLAUDE")
TOKEN = re.compile(rb"gh[pousr]_[A-Za-z0-9]{20}|github_pat_[A-Za-z0-9]|-----BEGIN [A-Z ]*PRIVATE KEY-----\r?\n[A-Za-z0-9+/]{40}")
UNWANTED = re.compile(r"(?i)(^|[./\\])_?imaging_?math\b|(^|[./\\])ImageMath\b")     # CVE-2026-137940: the app doesn't use it, so it isn't shipped
ok = True


def unwanted(names) -> list[str]:
    return sorted(n for n in names if UNWANTED.search(n))


def check(label, cond, more=""):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label + (f": {more}" if more and not cond else ""))


def terms() -> dict[str, set[str]]:
    """What must not be in it: this PC's paths, and what the app knows about the person using it."""
    t: dict[str, set[str]] = {}

    def add(kind, value):
        value = str(value or "").strip().lower()
        if len(value) >= 4:
            t.setdefault(kind, set()).update({value, value.replace("\\", "/"), value.replace("\\", "\\\\")})
    if not os.environ.get("GITHUB_ACTIONS"):        # there it's GitHub's own, also in packages that others built on GitHub
        add("this PC's user folder", Path.home())
    add("the project's folder", ROOT)
    mine = Path(os.environ.get("APPDATA", "")) / "CMSSync" / "settings.json"
    if mine.is_file():
        s = json.loads(mine.read_text(encoding="utf-8"))
        add("Windows user", getpass.getuser())
        for kind, key in (("CMS login", "username"), ("CMS name", "cms_name"), ("shown name", "display_name")):
            add(kind, s.get(key))
        for sem in [s, *(s.get("semesters") or {}).values()]:
            add("folder", sem.get("root_folder"))
            for c in (sem.get("courses") or {}).values():
                add("course code", c.get("code"))
                add("course name (can be an ordinary word)", c.get("name"))
    print("looking for:", ", ".join(t), "" if mine.is_file() else "(the app isn't used on this PC, so there is no personal list)")
    return t


def details(exe: Path) -> tuple[dict, list]:
    """Properties > Details: the texts, and the two version numbers."""
    pe = pefile.PE(str(exe), fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
    texts = {k.decode(): v.decode() for group in getattr(pe, "FileInfo", []) for part in group if hasattr(part, "StringTable") for t in part.StringTable for k, v in t.entries.items()}
    f = pe.VS_FIXEDFILEINFO[0] if hasattr(pe, "VS_FIXEDFILEINFO") else None
    pe.close()
    return texts, [(ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF) for ms, ls in ((f.FileVersionMS, f.FileVersionLS), (f.ProductVersionMS, f.ProductVersionLS))] if f else []


def strings(code, out):
    out.append(code.co_filename)
    for x in code.co_consts:
        if hasattr(x, "co_consts"):
            strings(x, out)
        elif isinstance(x, (str, bytes)):
            out.append(x if isinstance(x, str) else x.decode("latin1"))


def main() -> int:
    exe = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "dist" / "CMSSync.exe").resolve()
    pack = exe.parent / "CMSSync.zip"
    raw, a, private = exe.read_bytes(), CArchiveReader(str(exe)), terms()

    def look(b: bytes) -> set[str]:
        texts = b.decode("utf-8", "ignore").lower(), b.decode("utf-16-le", "ignore").lower()
        found = {k for k, v in private.items() if any(x in t for x in v for t in texts)}
        return found | ({"token or key"} if TOKEN.search(b) else set())

    print(f"{exe.name}: {len(a.toc)} files, {len(raw):,} bytes")
    names = {n.replace("\\", "/"): n for n in a.toc}

    def content(n):
        b = a.extract(n)
        return (b[-1] if isinstance(b, tuple) else b) or b""
    bad = [n for n in names if PRIVATE_FILE.search(n)]
    check("no settings, databases, logs, tests or private files", not bad, bad)
    unix = lambda b: b.replace(b"\r\n", b"\n")          # git writes either kind of line end, depending on the PC
    static = {p.relative_to(ROOT).as_posix(): p for p in (ROOT / "cmssync/static").rglob("*") if p.is_file()} | {n: ROOT / n for n in LOOSE}
    wrong = [n for n, p in static.items() if n not in names or unix(content(names[n])) != unix(p.read_bytes())]
    extra = [n for n in names if n.startswith("cmssync/") and n not in static]
    check(f"the page, pictures and licences are those of the project ({len(static)} files)", not wrong and not extra, wrong + extra)

    found = {n: h for n, real in names.items() if (h := look(content(real)))}
    modules = a.open_embedded_archive(next(n for n in a.toc if n.lower().startswith("pyz")))
    want = {"cmssync." + p.stem for p in (ROOT / "cmssync").glob("*.py") if p.stem != "__init__"}
    check(f"all {len(want)} modules of the app are in it, and no tests", want <= set(modules.toc) and not [n for n in modules.toc if n.split(".")[0] == "tests"], want - set(modules.toc))
    left = unwanted([*names, *modules.toc])
    check("Pillow's ImageMath isn't in it (CVE-2026-137940)", not left and "PIL.Image" in modules.toc, left)
    inside = None
    for n in modules.toc:
        code = modules.extract(n)
        if hasattr(code, "co_consts"):
            out: list[str] = []
            strings(code, out)
            if h := look("\n".join(out).encode("utf-8", "ignore")):
                found["module " + n] = h
            if n == "cmssync.version":
                inside = [x for x in code.co_consts if isinstance(x, str) and re.fullmatch(r"\d+\.\d+\.\d+(?:-[a-z]+\.\d+)?", x)]
    words = {n: h for n, h in found.items() if all("ordinary word" in k for k in h)}
    if words:
        print("     a course name that can be an ordinary word is in:", list(words))
    check("no personal data, paths of this PC, tokens or keys", not (set(found) - set(words)), {n: h for n, h in found.items() if n not in words})
    heads = re.findall(r"^## (\S+)", content("CHANGELOG.md").decode("utf-8"), re.M) if "CHANGELOG.md" in a.toc else []
    check(f"version {version.VERSION}, also at the top of its changelog", inside == [version.VERSION] and heads[:1] == [version.VERSION], (inside, heads))
    texts, numbers = details(exe)
    check("Windows shows the right name and version in Properties > Details", texts == version_info.TEXTS and numbers == [version_info.NUMBERS] * 2, (texts, numbers))
    check("not packed with UPX", b"UPX!" not in raw[:1_000_000])
    kinds = json.loads(bootloader.NOTE.read_text(encoding="utf-8")) if bootloader.NOTE.is_file() else {}
    own = bootloader.code(exe) == kinds.get("ours")
    if os.environ.get("OWN_BOOTLOADER"):
        check("its bootloader was compiled in this build", own)
    else:
        print("     its bootloader:", "compiled here" if own else "PyInstaller's ready-made one, or from another build")
    tag = os.environ.get("BUILD_TAG")
    if tag:
        check(f"the tag {tag} is that version", tag == "v" + version.VERSION)

    ico = (ROOT / "cmssync/static/icon.ico").read_bytes()
    parts = [struct.unpack("<II", ico[14 + 16 * i:22 + 16 * i]) for i in range(struct.unpack("<H", ico[4:6])[0])]
    check(f"the S icon, all {len(parts)} sizes", parts and all(ico[off:off + size] in raw for size, off in parts))
    with zipfile.ZipFile(pack) as z:
        check("the zip has the app, READ ME and the licences, nothing else", z.namelist() == ZIPPED, z.namelist())
        check("the zip has this same exe", z.read("CMSSync.exe") == raw)
        texts = {n: look(z.read(n)) for n in ZIPPED[1:]}
        check("nothing personal in the zip's texts", not any(k for h in texts.values() for k in h if "ordinary word" not in k), texts)
    print("\nSHA-256")
    for f in (exe, pack):
        print(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}  ({f.stat().st_size:,} bytes)")
    print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
