# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes THIRD_PARTY_NOTICES.md: everything CMSSync.exe contains that others made, with the licence texts.

    .venv\\Scripts\\python tools\\notices.py            write it (after changing requirements.txt, or updating a package)
    .venv\\Scripts\\python tools\\notices.py CMSSync.exe  only check that nothing in the exe is missing from the list
"""
import importlib.metadata as md
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "cmssync" / "static"
PDFJS = STATIC / "pdfjs"
# package: (its modules in the exe, licence)
PACKAGES = {
    "annotated-doc": ("annotated_doc", "MIT"), "annotated-types": ("annotated_types", "MIT"), "anyio": ("anyio", "MIT"),
    "beautifulsoup4": ("bs4", "MIT"), "bottle": ("bottle", "MIT"), "certifi": ("certifi", "MPL-2.0"), "cffi": ("cffi _cffi_backend", "MIT-0"),
    "charset-normalizer": ("charset_normalizer", "MIT"), "click": ("click", "BSD-3-Clause"), "clr_loader": ("clr_loader", "MIT"),
    "cryptography": ("cryptography", "Apache-2.0 OR BSD-3-Clause; contains OpenSSL (Apache-2.0)"), "fastapi": ("fastapi", "MIT"),
    "h11": ("h11", "MIT"), "hijridate": ("hijridate", "MIT"), "idna": ("idna", "BSD-3-Clause"), "jaraco.classes": ("jaraco", "MIT"),
    "jaraco.context": ("jaraco", "MIT"), "jaraco.functools": ("jaraco", "MIT"), "keyring": ("keyring", "MIT"), "more-itertools": ("more_itertools", "MIT"),
    "opentelemetry-api": ("opentelemetry", "Apache-2.0"), "packaging": ("packaging", "Apache-2.0 OR BSD-2-Clause"),
    "pillow": ("PIL", "MIT-CMU; its licence file lists the image libraries inside it"), "proxy_tools": ("proxy_tools", "MIT"),
    "pycparser": ("pycparser", "BSD-3-Clause"), "pydantic": ("pydantic", "MIT"), "pydantic_core": ("pydantic_core", "MIT"),
    "pypdf": ("pypdf", "BSD-3-Clause"), "pyspnego": ("spnego", "MIT"), "pystray": ("pystray", "LGPL-3.0"), "pythonnet": ("pythonnet clr", "MIT"),
    "pywebview": ("webview", "BSD-3-Clause; contains Microsoft WebView2, see below"), "pywin32-ctypes": ("win32ctypes", "BSD-3-Clause"),
    "requests": ("requests", "Apache-2.0"), "requests_ntlm": ("requests_ntlm", "ISC"), "Send2Trash": ("send2trash", "BSD-3-Clause"),
    "setuptools": ("setuptools", "MIT; contains importlib_metadata (Apache-2.0)"), "six": ("six", "MIT"), "soupsieve": ("soupsieve", "MIT"),
    "sspilib": ("sspilib", "MIT"), "starlette": ("starlette", "BSD-3-Clause"), "typing-inspection": ("typing_inspection", "MIT"),
    "typing_extensions": ("typing_extensions", "PSF-2.0"), "urllib3": ("urllib3", "MIT"), "uvicorn": ("uvicorn", "BSD-3-Clause"),
}
WEBVIEW2 = """Copyright (C) Microsoft Corporation. All rights reserved.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the
following conditions are met:

   * Redistributions of source code must retain the above copyright notice, this list of conditions and the following
     disclaimer.
   * Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following
     disclaimer in the documentation and/or other materials provided with the distribution.
   * The name of Microsoft Corporation, or the names of its contributors may not be used to endorse or promote products
     derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES,
INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE."""


def other_parts() -> list[tuple[str, str, str, list]]:
    """(what, version, licence, licence files or texts) of everything that isn't a Python package."""
    pyi = md.distribution("pyinstaller")
    viewer = (PDFJS / "pdf.min.mjs").read_text(encoding="utf-8")
    number = re.search(r"pdfjsVersion = (\S+)", viewer)
    return [
        ("Python, with OpenSSL, SQLite, Tcl/Tk, libffi, zlib, bzip2, XZ and expat", sys.version.split()[0], "PSF-2.0 and the licences in its text", [Path(sys.base_prefix) / "LICENSE.txt"]),
        ("PyInstaller bootloader (starts the exe)", pyi.version, "GPL-2.0-or-later, with an exception that allows any licence for the app", [p.locate() for p in pyi.files if p.name.startswith("COPYING")]),
        ("Microsoft WebView2 SDK files (in pywebview)", "1.0.3856.49", "BSD-3-Clause", [WEBVIEW2]),
        ("pdf.js", number[1] if number else "", "Apache-2.0", [PDFJS / "LICENSE"]),
        ("Adobe CMap files (in pdf.js)", "", "BSD-3-Clause", [PDFJS / "cmaps/LICENSE"]),
        ("ICC colour profile (in pdf.js)", "", "CC0-1.0", [PDFJS / "iccs/LICENSE"]),
        ("Foxit fonts from PDFium (in pdf.js)", "", "BSD-3-Clause", [PDFJS / "standard_fonts/LICENSE_FOXIT"]),
        ("Liberation Sans (replaces the older one in pdf.js)", "2.1.5", "OFL-1.1", [PDFJS / "standard_fonts/LICENSE_LIBERATION"]),
        ("OpenJPEG, JBIG2 (PDFium) and qcms decoders (in pdf.js)", "", "BSD-2-Clause, BSD-3-Clause, MIT, Apache-2.0", sorted((PDFJS / "wasm").glob("LICENSE*"))),
        ("Barlow font", "", "OFL-1.1", [STATIC / "fonts/OFL-Barlow.txt"]),
        ("JetBrains Mono font", "", "OFL-1.1", [STATIC / "fonts/OFL.txt"]),
        ("Lucide icons", "", "ISC", [STATIC / "icons-LICENSE.txt"]),
    ]


def licence_files(name: str) -> list[Path]:
    keep = re.compile(r"LICEN[CS]E|COPYING|NOTICE", re.I)
    return [Path(f.locate()) for f in md.distribution(name).files or [] if ".dist-info" in str(f) and keep.search(f.name)]


def write():
    rows, texts, seen = [], [], {}

    def add(what, version, licence, sources):
        rows.append(f"| {what} | {version} | {licence} |")
        for s in sources:
            text = (s if isinstance(s, str) else Path(s).read_text(encoding="utf-8", errors="replace")).replace("\r\n", "\n").strip("\n")
            text = "\n".join(line.rstrip() for line in text.split("\n"))
            seen.setdefault(text, []).append(what)
        if not sources:
            texts.append(f"### {what}\n\nIt comes without a licence file; its own package information says: {licence}.\n")
    for part in other_parts():
        add(*part)
    for name, (_, licence) in PACKAGES.items():
        add(name, md.version(name), licence, licence_files(name))
    for text, who in seen.items():
        fence = "`" * max(3, 1 + max((len(x) for x in re.findall(r"`+", text)), default=0))
        texts.append(f"### {', '.join(dict.fromkeys(who))}\n\n{fence}text\n{text}\n{fence}\n")
    out = ROOT / "THIRD_PARTY_NOTICES.md"
    out.write_text("# Third-party notices\n\nCMS Sync is licensed under GPL-3.0-or-later (see LICENSE). `CMSSync.exe` also contains the parts below, made by others.\n"
                   "Every one of them has an open licence that can be combined with GPL-3.0.\n\n"
                   "The Microsoft C++ runtime files that come with Python (`VCRUNTIME140*.dll`) are system libraries in the sense of\n"
                   "GPL-3.0 section 1. Bahnschrift and Segoe UI are used only if your Windows has them; they are not included.\n\n"
                   "Made by `tools/notices.py`.\n\n| Part | Version | Licence |\n|---|---|---|\n" + "\n".join(rows) + "\n\n## Licence texts\n\n" + "\n".join(texts),
                   encoding="utf-8", newline="\n")
    print("wrote", out.name, len(rows), "parts", out.stat().st_size // 1024, "KB")


# in the Python row of the list: its own DLLs, OpenSSL, libffi, SQLite, Tcl/Tk, zlib and the Microsoft C++ runtime
PYTHON_FILES = {"python3", "python312", "VCRUNTIME140", "VCRUNTIME140_1", "libcrypto-3", "libssl-3", "libffi-8", "sqlite3", "tcl86t", "tk86t", "zlib1"}


def check(exe: str) -> int:
    """Reads the exe (doesn't start it)."""
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(exe)
    inside = set()
    for pyz in [x for x in archive.toc if x.endswith(".pyz")]:
        inside |= {x.split(".")[0] for x in archive.open_embedded_archive(pyz).toc}
    known = {m for mods, _ in PACKAGES.values() for m in mods.split()} | set(sys.stdlib_module_names) | {"cmssync", "main"}
    for f in [x.replace("\\", "/") for x in archive.toc if x.lower().endswith((".dll", ".pyd", ".exe"))]:
        top = f.split("/")[0].split(".")[0]         # the package's folder, or a file of Python itself
        if "/" in f or top not in PYTHON_FILES:
            inside.add(top)
    missing = sorted(x for x in inside - known if not x.startswith(("pyi", "_pyi", "_pyinstaller", "_distutils_hack")))
    print("not in the list:", missing or "nothing")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(check(sys.argv[1]) if len(sys.argv) > 1 else write())
