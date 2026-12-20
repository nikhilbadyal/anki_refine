"""Opt-in card-content layer: Japanese reading polish, typed-answer and
audio-button styling, and reading comfort.

This is the only part of Refine that touches card rendering, so it is off
by default and deliberately minimal:
- every rule is zero-specificity (:where), so any card-template rule wins;
- the card webviews get no Refine tokens, fonts or html.refine class (those
  remap Anki's --canvas and would change card backgrounds);
- it only adds html classes (rf-cards-ja, rf-furigana-hover,
  rf-cards-controls, rf-cards-type); the controls rules match the
  specificity of Anki's own rules for those elements (see cards.css).
"""

from __future__ import annotations

from .base import WebSurface


class CardsSurface(WebSurface):
    id = "cards"
    requires_hooks = ("webview_will_set_content",)
    contexts = ("Reviewer", "BrowserPreviewer", "CardLayout")
    css = ("cards.css",)
    scope = "cards"  # restricted: see Registry._on_set_content

    def flags(self, cfg: dict) -> dict[str, bool]:
        c = cfg.get("cards", {})
        ja = bool(c.get("japanese"))
        return {
            "rf-cards-ja": ja,
            "rf-furigana-hover": ja and bool(c.get("furigana_hover")),
            # typed-answer box and comparison, audio replay buttons
            "rf-cards-controls": bool(c.get("controls")),
            # line height, line length, CJK fonts
            "rf-cards-type": bool(c.get("typography")),
        }
