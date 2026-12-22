# SPDX-License-Identifier: GPL-3.0-or-later
"""The colours and fonts, defined once: the dashboard (as CSS variables), the logo and the tray icon use these.

German flag theme: black base, dark grey surfaces, red for New and alerts, gold for buttons,
the selected tab, progress and Updated.
"""

BLACK = "#000000"
SURFACE = "#1A1A1A"
RED = "#DD0000"
GOLD = "#FFCE00"
WHITE = "#FFFFFF"

# one per course, handed out in order (the student can change them in Courses). No red or gold:
# those already mean "New / problem" and "button / Updated".
COURSE_COLOURS = ["#4C9AFF", "#36B37E", "#B07CFF", "#00B8D9", "#FF8B3D", "#F06292", "#8FBF3F", "#A1887F"]

# writing on PDFs: highlighter, and pen / text
NOTE_COLOURS = {"yellow": "#FFF066", "green": "#7BE88E", "red": "#FF8A8A", "blue": "#80D4FF"}
PEN_COLOURS = {"black": "#111111", "red": "#D50000", "blue": "#1552D6", "green": "#0B8043"}

PALETTE = {"black": BLACK, "surface": SURFACE, "red": RED, "gold": GOLD, "white": WHITE}

# Bahnschrift and Segoe UI are used if Windows has them, never bundled; Barlow and JetBrains Mono are in static/fonts (OFL licence)
FONTS = {
    "font-head": "Bahnschrift,Barlow,'Segoe UI',sans-serif",    # headings, buttons
    "font-body": "'Segoe UI',system-ui,sans-serif",
    "font-num": "'JetBrains Mono',Consolas,monospace",          # sizes, counts, numbers
}

# what each colour is used for. Dark is the default.
DARK = {
    "bg": BLACK, "card": SURFACE, "raised": "#262626", "ink": "#f2f2f2", "muted": "#a3a3a3", "line": "#333333",
    "ink-accent": GOLD,                                         # gold as TEXT: dark mode only
    "soft": "color-mix(in srgb, var(--gold) 14%, transparent)",
    "updwait-bg": "transparent",
    "focus-ring": "none",
    "tick": GOLD, "tick-bg": BLACK,                             # checkbox: gold tick on dark
}
LIGHT = {
    "bg": "#f4f4f4", "card": WHITE, "raised": "#ececec", "ink": "#111111", "muted": "#595959", "line": "#dcdcdc",
    "ink-accent": "#111111",                                    # never gold text on a light background
    "soft": GOLD,                                               # gold only as a fill, with black text on it
    "updwait-bg": "color-mix(in srgb, var(--gold) 35%, transparent)",
    "focus-ring": "0 0 0 4px var(--black)",                     # so the gold focus ring can be seen
    "tick": BLACK, "tick-bg": GOLD,                             # black tick on a gold fill
}


def _block(selector: str, values: dict, extra: str = "") -> str:
    return selector + "{" + extra + "".join(f"--{k}:{v};" for k, v in values.items()) + "}"


def css() -> str:
    return (_block(":root", {**PALETTE, **FONTS, **DARK}, "color-scheme:dark;")
            + _block(":root[data-theme=light]", LIGHT, "color-scheme:light;"))
