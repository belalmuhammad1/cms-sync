# SPDX-License-Identifier: GPL-3.0-or-later
"""The colours and fonts, defined once: the dashboard (as CSS variables), the logo and the tray icon use these.

Windows 11's own greys, light and dark. The flag's colours only as accents: gold for the main button, the chosen
menu entry and Updated, red for New and problems.
"""

BLACK = "#000000"
RED = "#DD0000"
GOLD = "#FFCE00"
WHITE = "#FFFFFF"

# one per course, handed out in order (the student can change them). No red or gold:
# those already mean "New / problem" and "button / Updated".
COURSE_COLOURS = ["#2F7DD3", "#8A5CD1", "#2E9E6A", "#D46A1F", "#C2337A", "#5E7A8C", "#0E8F8F", "#94703C"]

# writing on PDFs: highlighter, and pen / text
NOTE_COLOURS = {"yellow": "#FFF066", "green": "#7BE88E", "red": "#FF8A8A", "blue": "#80D4FF"}
PEN_COLOURS = {"black": "#111111", "red": "#D50000", "blue": "#1552D6", "green": "#0B8043"}

# the page's own red: for New and problems (RED above is the logo's and the tray's)
ALERT = "#C42B1C"

PALETTE = {"black": BLACK, "red": ALERT, "gold": GOLD, "white": WHITE, "on-gold": "#1A1A1A"}

# Segoe UI Variable is Windows 11's own font; Windows 10 has Segoe UI. Neither is bundled.
FONTS = {
    "font-head": "'Segoe UI Variable Display','Segoe UI',system-ui,sans-serif",     # headings
    "font-body": "'Segoe UI Variable Text','Segoe UI',system-ui,sans-serif",
}

# what each colour is used for: bg = behind everything, panel = the page, card = on the page
LIGHT = {
    "bg": "#F3F3F3", "panel": "#F9F9F9", "card": WHITE, "raised": "#F0F0F0", "ink": "#1A1A1A", "muted": "#5F5F5F", "line": "#E5E5E5",
    "edge": "#8A8A8A",                                          # around fields and tick boxes, so they can be seen
    "track": "#ECECEC",                                         # behind progress bars and switches
    "hover": "rgba(0,0,0,.05)", "sel": "rgba(0,0,0,.06)",       # menu and list: the mouse is on it, it's chosen
    "ink-accent": "#1A1A1A",                                    # never gold text on a light background
    "soft": "#FFF8DB", "soft-line": "#F2DE8A",                  # a picked row, a note
    "mark": "#E0B000",                                          # the line next to what's chosen
    "alert-ink": ALERT,                                         # a problem's icon and edge
    "good": "#2E7D55",                                          # studied
    "updwait-bg": "#FFF8DB",
    "focus": "#8A6800",
    "shadow": "0 8px 24px rgba(0,0,0,.14)",
}
DARK = {
    "bg": "#202020", "panel": "#272727", "card": "#2D2D2D", "raised": "#383838", "ink": "#F3F3F3", "muted": "#B3B3B3", "line": "#3A3A3A",
    "edge": "#8F8F8F",
    "track": "#454545",
    "hover": "rgba(255,255,255,.06)", "sel": "rgba(255,255,255,.08)",
    "ink-accent": GOLD,                                         # gold as TEXT: dark only
    "soft": "#3D3720", "soft-line": "#6B5A1C",
    "mark": "#E0B000",
    "alert-ink": "#FF8A7D",                                     # the red itself is too dark to see here
    "good": "#4CC38A",
    "updwait-bg": "transparent",
    "focus": GOLD,
    "shadow": "0 8px 24px rgba(0,0,0,.45)",
}

THEMES = ("system", "light", "dark")                            # system: like Windows (the default)
TEXT_SIZES = ("small", "normal", "large")
DENSITIES = ("compact", "comfortable")


def windows_light() -> bool:
    """Is Windows set to light for apps? For the window's colour before the page is there; the page asks the browser itself."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return bool(winreg.QueryValueEx(k, "AppsUseLightTheme")[0])
    except (ImportError, OSError):
        return True                                             # what Windows does without the setting


def background(choice: str) -> str:
    return (LIGHT if choice == "light" or choice != "dark" and windows_light() else DARK)["bg"]


def _block(selector: str, values: dict, extra: str = "") -> str:
    return selector + "{" + extra + "".join(f"--{k}:{v};" for k, v in values.items()) + "}"


def css() -> str:
    return (_block(":root", {**PALETTE, **FONTS, **DARK}, "color-scheme:dark;")
            + _block(":root[data-theme=light]", LIGHT, "color-scheme:light;"))
