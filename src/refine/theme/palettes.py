"""Base palettes: neutrals per theme and the selectable accent colours."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class Accent:
    id: str
    label: str
    light: str
    dark: str


ACCENTS: Dict[str, Accent] = {
    a.id: a
    for a in (
        Accent("jade", "Jade", "#1E8466", "#5FCFA6"),
        Accent("blue", "Blue", "#2F6FEB", "#6EA8FE"),
        Accent("indigo", "Indigo", "#5B5BD6", "#8B8DF8"),
        Accent("violet", "Violet", "#7C4DDB", "#B197FC"),
        Accent("rose", "Rose", "#D6336C", "#F77FA6"),
        Accent("amber", "Amber", "#AB640D", "#F2B33D"),
        Accent("teal", "Teal", "#0E7C86", "#4FC3CF"),
        Accent("graphite", "Graphite", "#3F3F46", "#D4D4D8"),
    )
}

NEUTRAL_LIGHT: Dict[str, str] = {
    "bg": "#F6F5F2",
    "surface": "#FFFFFF",
    "surface-hover": "#F1F0EC",
    "surface-active": "#E9E7E2",
    "surface-sunken": "#EFEDE8",
    "border": "rgba(0, 0, 0, 0.07)",
    "border-strong": "rgba(0, 0, 0, 0.14)",
    "text": "#1C1B19",
    # muted/faint both meet WCAG AA (4.5:1) on every surface they sit on
    "text-muted": "#57544E",
    "text-faint": "#67645E",
    "overlay": "rgba(0, 0, 0, 0.035)",
}

NEUTRAL_DARK: Dict[str, str] = {
    "bg": "#1A1918",
    "surface": "#222120",
    "surface-hover": "#2A2927",
    "surface-active": "#31302D",
    "surface-sunken": "#151413",
    "border": "rgba(255, 255, 255, 0.06)",
    "border-strong": "rgba(255, 255, 255, 0.12)",
    "text": "#ECEBE7",
    "text-muted": "#B5B2A9",
    "text-faint": "#9B9890",
    "overlay": "rgba(255, 255, 255, 0.04)",
}

# State colours (text-usable)
STATE_LIGHT: Dict[str, str] = {
    "new": "#2F6BD8", "learn": "#C24A33", "review": "#1E8654",
    "again": "#C24A33", "hard": "#A86A12", "good": "#1E8654", "easy": "#2F6BD8",
}
STATE_DARK: Dict[str, str] = {
    "new": "#7AA9F5", "learn": "#F08A7A", "review": "#6FD3A0",
    "again": "#F08A7A", "hard": "#E8B04A", "good": "#6FD3A0", "easy": "#7AA9F5",
}

# High contrast: pure black/white canvases, solid borders, every text colour
# at WCAG AAA (7:1) or better. State and accent colours are pushed to 7:1 by
# tokens() rather than listed here, so custom accents get the same treatment.
NEUTRAL_LIGHT_HC: Dict[str, str] = {
    "bg": "#FFFFFF",
    "surface": "#FFFFFF",
    "surface-hover": "#EDEDED",
    "surface-active": "#E0E0E0",
    "surface-sunken": "#F3F3F3",
    "border": "rgba(0, 0, 0, 0.38)",
    "border-strong": "rgba(0, 0, 0, 0.62)",
    "text": "#000000",
    "text-muted": "#262626",
    "text-faint": "#333333",
    "overlay": "rgba(0, 0, 0, 0.06)",
}

NEUTRAL_DARK_HC: Dict[str, str] = {
    "bg": "#000000",
    "surface": "#0D0D0D",
    "surface-hover": "#1C1C1C",
    "surface-active": "#292929",
    "surface-sunken": "#000000",
    "border": "rgba(255, 255, 255, 0.4)",
    "border-strong": "rgba(255, 255, 255, 0.65)",
    "text": "#FFFFFF",
    "text-muted": "#E6E6E6",
    "text-faint": "#D4D4D4",
    "overlay": "rgba(255, 255, 255, 0.08)",
}
