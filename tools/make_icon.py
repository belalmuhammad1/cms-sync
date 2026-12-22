# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes every logo and icon file of CMS Sync from the SVGs in branding/ (Windows only).

    .venv\\Scripts\\python tools\\make_icon.py [preview-sheet.png]

Writes into cmssync/static:
  brand/mark.svg, mark-dark.svg          the S, for the sidebar and the title bar (light / dark theme)
  brand/logo-full.svg, logo-full-dark.svg  S + "CMS Sync", the text as outlines of Barlow Bold
  brand/icon-tile.svg                    the browser tab
  icon.ico       icon-tile, 16-256 px: taskbar, Alt+Tab, shortcuts, Start menu, the exe
  icon-mini.ico  two sync arrows, red and gold, no letters: ONLY the tray icon
The SVGs are drawn by Edge (part of Windows). The wordmark's font is static/fonts/Barlow-Bold.ttf (OFL licence).
"""
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cmssync.theme import BLACK, GOLD, RED  # noqa: E402

SRC = ROOT / "branding"
OUT = ROOT / "cmssync" / "static"
BRAND = OUT / "brand"
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]   # 20/40: 125 % screens
MINI_SIZES = [16, 20, 24, 32, 40, 48, 64]
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def render(svg: Path, width: int, height: int) -> Image.Image:
    """The SVG as a picture with a transparent background."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        page, shot = Path(tmp) / "page.html", Path(tmp) / "shot.png"
        page.write_text(f'<body style="margin:0"><img src="{svg.as_uri()}" style="display:block;width:{width}px;height:{height}px">')
        subprocess.run([str(EDGE), "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                        "--default-background-color=00000000", f"--user-data-dir={tmp}/profile", "--allow-file-access-from-files",
                        f"--window-size={width},{height}", f"--screenshot={shot}", page.as_uri()],
                       check=True, capture_output=True, timeout=60)
        for _ in range(150):                    # Edge answers before the picture is written
            try:
                with Image.open(shot) as img:
                    return img.convert("RGBA").crop((0, 0, width, height))
            except (OSError, SyntaxError):
                time.sleep(0.2)
        raise RuntimeError(f"Edge made no picture of {svg.name}")


def outlined(svg: str) -> str:
    """The same SVG with every <text> as a <path>."""
    import clr
    from System import Uri  # noqa: E402
    for name in ("PresentationCore", "PresentationFramework", "WindowsBase"):
        clr.AddReference(f"{name}, Version=4.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35")
    from System.Globalization import CultureInfo
    from System.Windows import FlowDirection, FontStretches, FontStyles, FontWeights, Point
    from System.Windows.Media import Brushes, FontFamily, FormattedText, PathGeometry, Typeface
    inv = CultureInfo.InvariantCulture
    face = Typeface(FontFamily(Uri((OUT / "fonts").as_uri() + "/"), "./#Barlow"), FontStyles.Normal, FontWeights.Bold, FontStretches.Normal)
    found, glyphs = face.TryGetGlyphTypeface(None)
    assert found and glyphs.FontUri.LocalPath.lower().endswith("barlow-bold.ttf"), "the wordmark must not use another font"

    def path(m: re.Match) -> str:
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', m[1]))
        assert a["font-family"].startswith("Barlow") and a["font-weight"] == "700"
        t = FormattedText(m[2], inv, FlowDirection.LeftToRight, face, float(a["font-size"]), Brushes.Black, 1.0)
        x = float(a["x"]) - (t.WidthIncludingTrailingWhitespace if a.get("text-anchor") == "end" else 0)
        shape = PathGeometry.CreateFromGeometry(t.BuildGeometry(Point(x, float(a["y"]) - t.Baseline)))
        d = re.sub(r"^F[01]", "", shape.ToString(inv))
        d = re.sub(r"-?\d+\.\d+(E-?\d+)?", lambda n: f"{float(n[0]):.2f}".rstrip("0").rstrip("."), d)
        return f'<path d="{d}" fill="{a["fill"]}"/>'
    svg = re.sub(r"<metadata>.*?</metadata>", "", svg, flags=re.S)     # its signature is for the original file
    return re.sub(r"<text ([^>]*)>([^<]*)</text>", path, svg)


def draw_small(size: int) -> Image.Image:
    """Black rounded square, two arrows chasing each other: red on top going right, gold below going left."""
    scale = 8
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=s * 0.18, fill=BLACK)
    c, r, w = s / 2, s * 0.29, s * 0.155        # centre, circle radius, stroke

    def at(deg: float, radius: float):          # 0 = 3 o'clock, clockwise (y points down)
        return c + radius * math.cos(math.radians(deg)), c + radius * math.sin(math.radians(deg))

    for start, colour in ((180, RED), (0, GOLD)):
        end = start + 112
        d.arc((c - r - w / 2, c - r - w / 2, c + r + w / 2, c + r + w / 2), start, end, fill=colour, width=int(w))
        # arrow head: base across the end of the arc, tip further round the circle
        d.polygon([at(end - 2, r + w * 1.2), at(end - 2, r - w * 1.2), at(end + 48, r)], fill=colour)
    return img.resize((size, size), Image.LANCZOS)


def main():
    BRAND.mkdir(parents=True, exist_ok=True)
    for src, name in (("icon-mark", "mark"), ("icon-mark-dark-mode", "mark-dark"), ("icon-tile", "icon-tile")):
        shutil.copyfile(SRC / f"{src}.svg", BRAND / f"{name}.svg")
    for src, name in (("logo-full", "logo-full"), ("logo-full-dark-mode", "logo-full-dark")):
        (BRAND / f"{name}.svg").write_text(outlined((SRC / f"{src}.svg").read_text(encoding="utf-8")), encoding="utf-8")
    tile = render(SRC / "icon-tile.svg", 2048, 2048)
    frames = [tile.resize((n, n), Image.BOX) for n in SIZES]       # plain average: no light rim, as LANCZOS gives
    minis = [draw_small(n) for n in MINI_SIZES]
    # Pillow writes every size listed, taking each from the matching frame
    frames[-1].save(OUT / "icon.ico", sizes=[(n, n) for n in SIZES], append_images=frames[:-1])
    minis[-1].save(OUT / "icon-mini.ico", sizes=[(n, n) for n in MINI_SIZES], append_images=minis[:-1])
    print("wrote brand/*.svg, icon.ico, icon-mini.ico in", OUT)
    if len(sys.argv) > 1:
        choice_sheet(tile, minis).save(sys.argv[1])
        print("sheet:", sys.argv[1])


def choice_sheet(tile: Image.Image, minis: list) -> Image.Image:
    """The arrows next to the S at 16/24/32 px, real size and 6x, on a light and a dark bar."""
    marks = {dark: render(SRC / f"icon-mark{'-dark-mode' if dark else ''}.svg", 2048, 2048) for dark in (False, True)}
    sheet = Image.new("RGB", (1330, 1000), "#ffffff")
    d = ImageDraw.Draw(sheet)
    from PIL import ImageFont
    font = ImageFont.truetype("segoeui.ttf", 20)
    for side, (bar, ink) in enumerate((("#f3f3f3", "#111111"), ("#1c1c1c", "#ffffff"))):
        x0 = side * 665
        d.rectangle((x0, 0, x0 + 665, 1000), fill=bar)
        rows = (("Now: sync arrows", None), ("S on its tile", tile), ("S without tile", marks[bool(side)]))
        for r, (label, art) in enumerate(rows):
            y = 20 + r * 330
            d.text((x0 + 20, y), f"{label}   (16 / 24 / 32 px, real size, then 6x)", fill=ink, font=font)
            x = x0 + 20
            for n in (16, 24, 32):
                f = minis[MINI_SIZES.index(n)] if art is None else art.resize((n, n), Image.BOX)
                sheet.paste(f, (x, y + 45), f)
                big = f.resize((n * 6, n * 6), Image.NEAREST)
                bx = x0 + 20 + {16: 0, 24: 116, 32: 280}[n]
                sheet.paste(big, (bx, y + 95), big)
                x += n + 20
    return sheet


if __name__ == "__main__":
    main()
