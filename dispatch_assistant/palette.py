"""Colour palettes for the user interface and HTML reports (no Qt imports).

Two themes (operator 2026-11-17): DAY (light, "paper") and NIGHT (neutral dark, "graphite"). Code never writes
a colour literal: Qt code calls ``c("valid")``; HTML uses ``var(--valid)`` tokens and is passed through
``resolve()`` before it is displayed, so a theme switch changes every screen.
"""

from __future__ import annotations

import re

PALETTES: dict[str, dict[str, str]] = {
    "day": {
        # surfaces
        "bg": "#F3F2EE", "panel": "#FFFFFF", "panel2": "#F8F7F4", "border": "#DCD9D1", "input": "#FFFFFF",
        "side": "#E9E7E1", "side_sel": "#FFFFFF", "side_text": "#3B3F45",
        "banner_bg": "#FAF1D6", "banner_fg": "#5E4500",
        "sel": "#DCE6F3", "sel_text": "#1E2226",
        # text
        "text": "#1E2226", "muted": "#6A6E75", "info": "#1F4E8C", "accent": "#1F4E8C", "accent_text": "#FFFFFF",
        # status
        "valid": "#2E7A4C", "cond": "#A86A12", "invalid": "#B3261E", "unknown": "#5F6B7A", "na": "#8A8F96",
        "review": "#A85A12", "badge_text": "#FFFFFF", "invalid_bg": "#F6DCDA",
        "valid_bg": "#E3F0E7", "cond_bg": "#F6EAD6", "unknown_bg": "#E9EBEE", "shade": "#14161A",
        # EDTO map
        "map_bg": "#E6EAEE", "map_grid": "#D2D8DE", "map_coast": "#7C8A99", "map_marker": "#1E2226",
        "map_label": "#1E2226", "map_route": "#1F4E8C", "map_ia": "#A86A12", "map_ea": "#1F4E8C",
    },
    "night": {
        "bg": "#18191B", "panel": "#1F2023", "panel2": "#25262A", "border": "#323338", "input": "#161719",
        "side": "#141517", "side_sel": "#25262A", "side_text": "#B9B7B1",
        "banner_bg": "#211D14", "banner_fg": "#CFAE6B",
        "sel": "#33302A", "sel_text": "#F1EFEA",
        "text": "#E3E1DC", "muted": "#8F8D88", "info": "#A9B7C6", "accent": "#C9973F", "accent_text": "#18191B",
        "valid": "#7BBF7E", "cond": "#D7A44A", "invalid": "#E2665E", "unknown": "#9A9890", "na": "#6E6C68",
        "review": "#E0904A", "badge_text": "#18191B", "invalid_bg": "#4A2422",
        "valid_bg": "#22301F", "cond_bg": "#33291A", "unknown_bg": "#2B2B2C", "shade": "#000000",
        "map_bg": "#141517", "map_grid": "#26272B", "map_coast": "#5E5C57", "map_marker": "#E3E1DC",
        "map_label": "#E3E1DC", "map_route": "#E3E1DC", "map_ia": "#C9973F", "map_ea": "#8FB3D9",
    },
}
MODES = {"day": "Day (light)", "night": "Night (dark)"}
DEFAULT_MODE = "night"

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
