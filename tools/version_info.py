# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes build\\version_info.txt: what Windows shows in the exe's Properties > Details. PyInstaller puts it in the exe.

    .venv\\Scripts\\python tools\\version_info.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cmssync.version import VERSION, number  # noqa: E402

TEXTS = {"ProductName": "CMS Sync", "FileDescription": "CMS Sync", "ProductVersion": VERSION, "FileVersion": VERSION, "OriginalFilename": "CMSSync.exe"}
NUMBERS = (*number(VERSION)[:3], 0)         # Windows takes only numbers: a test version has those of the version it's for


def main() -> int:
    out = ROOT / "build" / "version_info.txt"
    out.parent.mkdir(exist_ok=True)
    texts = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in TEXTS.items())
    out.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={NUMBERS}, prodvers={NUMBERS}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [{texts}])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
""", encoding="utf-8")
    print("wrote", out.name, VERSION)
    return 0


if __name__ == "__main__":
    sys.exit(main())
