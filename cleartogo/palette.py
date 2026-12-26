"""Colour palettes for the user interface and HTML reports (no Qt imports).

Two themes (operator 2026-11-17; redesign "Clean Light" 2026-12-04): DAY (light, default) and NIGHT (dark). Code never writes
a colour literal: Qt code calls ``c("valid")``; HTML uses ``var(--valid)`` tokens and is passed through
``resolve()`` before it is displayed, so a theme switch changes every screen.
"""

from __future__ import annotations

import re

PALETTES: dict[str, dict[str, str]] = {
    # Redesign 2026-12-04 (operator chose concept B "Clean Light"): white cards on a cool grey page, a white icon
    # rail, one blue accent, pill-shaped status chips. Status colours keep their meaning (green / amber / red / grey).
    "day": {
        # surfaces
        "bg": "#F5F7FA", "panel": "#FFFFFF", "panel2": "#FAFBFC", "border": "#E3E8EF", "input": "#FFFFFF",
        "side": "#FFFFFF", "side_sel": "#E8F0FE", "side_text": "#5B6B80", "side_head": "#8593A6",
        "side_border": "#E3E8EF", "hover": "#F1F4F8", "accent_soft": "#F0F5FF",
        "banner_bg": "#FFFBEB", "banner_fg": "#92400E",
        "sel": "#E8F0FE", "sel_text": "#0F1B2D",
        # text
        "text": "#0F1B2D", "muted": "#5B6B80", "info": "#1648B8", "accent": "#1A56DB", "accent_text": "#FFFFFF",
        # status
        "valid": "#15803D", "cond": "#A16207", "invalid": "#B91C1C", "unknown": "#5B6B80", "na": "#8593A6",
        "review": "#B45309", "badge_text": "#FFFFFF", "invalid_bg": "#FEE2E2",
        "valid_bg": "#DCFCE7", "cond_bg": "#FEF3C7", "unknown_bg": "#EEF1F5", "shade": "#0F1B2D",
        # EDTO map
        "map_bg": "#E8EDF2", "map_grid": "#D3DBE3", "map_coast": "#7D8B9A", "map_marker": "#0F1B2D",
        "map_label": "#0F1B2D", "map_route": "#1A56DB", "map_ia": "#A16207", "map_ea": "#1A56DB",
        # main buttons, style A 'Ink' (operator 2026-12-26: the bright blue looked too 'AI made')
        "primary": "#0F1B2D", "primary_hover": "#26364D", "primary_text": "#FFFFFF",
        # Map layers (operator 2026-12-26)
        "map_apt": "#6B7686", "map_vor": "#1F6FB2", "map_ndb": "#8E44AD", "map_border": "#A493B8",
        "map_country": "#8A76A0", "map_awy": "#9AA9B8",
        # flight package import button (operator 2026-12-24: own colour, not a status colour)
        "import": "#0F766E", "import_bg": "#CCFBF1", "import_hover": "#99F6E4",
    },
    "night": {
        "bg": "#0F141A", "panel": "#161D25", "panel2": "#1A222C", "border": "#26313D", "input": "#121820",
        "side": "#161D25", "side_sel": "#1C2C44", "side_text": "#98A6B5", "side_head": "#6B7A8B",
        "side_border": "#26313D", "hover": "#1D2631", "accent_soft": "#172437",
        "banner_bg": "#2A2113", "banner_fg": "#F2C46D",
        "sel": "#1C2C44", "sel_text": "#EEF3F8",
        "text": "#E6EDF5", "muted": "#8693A2", "info": "#8DB4E8", "accent": "#4C8DF6", "accent_text": "#FFFFFF",
        "valid": "#4CC38A", "cond": "#E3A63B", "invalid": "#F06A63", "unknown": "#9AA5B1", "na": "#6B7682",
        "review": "#EC9150", "badge_text": "#0F141A", "invalid_bg": "#3A1D1F",
        "valid_bg": "#173226", "cond_bg": "#33281A", "unknown_bg": "#222A33", "shade": "#000000",
        "map_bg": "#0D1217", "map_grid": "#1E2731", "map_coast": "#56636F", "map_marker": "#E6EDF5",
        "map_label": "#E6EDF5", "map_route": "#E6EDF5", "map_ia": "#E3A63B", "map_ea": "#8DB4E8",
        "primary": "#E6EDF5", "primary_hover": "#FFFFFF", "primary_text": "#0F141A",
        "map_apt": "#8693A2", "map_vor": "#6FA8E8", "map_ndb": "#C08BDB", "map_border": "#6E5F84",
        "map_country": "#9C8DB3", "map_awy": "#3A4756",
        "import": "#2DD4BF", "import_bg": "#123331", "import_hover": "#174440",
    },
}
MODES = {"day": "Day (light)", "night": "Night (dark)"}
DEFAULT_MODE = "day"  # concept B is a light design (operator 2026-12-04)

STATUS_KEYS = {"VALID": "valid", "CONDITIONAL": "cond", "INVALID": "invalid", "UNKNOWN": "unknown",
               "NOT_APPLICABLE": "na", "NOT APPLICABLE": "na"}

_mode = DEFAULT_MODE


def set_mode(mode: str) -> None:
    global _mode
    _mode = mode if mode in PALETTES else DEFAULT_MODE


def mode() -> str:
    return _mode


def c(key: str) -> str:
    """Hex colour of ``key`` in the current theme."""
    return PALETTES[_mode][key]


def status_key(status: str) -> str:
    return STATUS_KEYS.get(str(getattr(status, "value", status)).upper(), "na")


def status_color(status) -> str:
    """Colour of a Status (enum or its value) in the current theme."""
    return c(status_key(status))


def status_bg(status) -> str:
    """Light tint behind a status (chips)."""
    k = status_key(status)
    return c({"valid": "valid_bg", "cond": "cond_bg", "invalid": "invalid_bg"}.get(k, "unknown_bg"))


def status_var(status) -> str:
    """HTML token of a Status colour, e.g. 'var(--valid)'."""
    return f"var(--{status_key(status)})"


_VAR = re.compile(r"var\(--([a-z0-9_]+)\)")


def resolve(html: str) -> str:
    """Replace ``var(--key)`` tokens with the current theme's colours (Qt rich text has no CSS variables)."""
    pal = PALETTES[_mode]
    return _VAR.sub(lambda m: pal.get(m.group(1), m.group(0)), html)
