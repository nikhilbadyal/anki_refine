"""Refine's web assets, read once per session and inlined into pages.

Anki rebuilds a page on every screen change, and its media server tells the
webview not to cache add-on JS and to cache CSS for only 10 seconds
(aqt/mediasrv.py). Linking our files would therefore cost a round trip to
Anki's Python server per file on most screen changes (measured: +12
requests, ~40-50 ms on the deck list). Inlining them costs nothing at load
time. Fonts stay as files (cached for an hour by the same server); their
URLs are made absolute because inlined CSS resolves against the page URL.
"""

from __future__ import annotations

import re
from pathlib import Path

_cache: dict[str, str] = {}


def text(web_dir: Path, rel: str) -> str:
    if rel not in _cache:
        try:
            _cache[rel] = (web_dir / rel).read_text("utf-8")
        except OSError:
            _cache[rel] = ""
    return _cache[rel]


def css(web_dir: Path, web_base: str, files: list[str]) -> str:
    """One <style> block with the given css files (relative to web/css)."""
    parts = []
    for f in files:
        body = text(web_dir, f"css/{f}")
        # url("../fonts/x.woff2") -> url("/_addons/<pkg>/web/fonts/x.woff2")
        body = re.sub(r'url\("\.\./', f'url("{web_base}/', body)
        parts.append(body)
    return "<style data-refine>" + "\n".join(parts) + "</style>"


def script(web_dir: Path) -> str:
    return "<script data-refine>" + text(web_dir, "js/refine.js").replace("</", "<\\/") + "</script>"


USER_CSS = "user.css"
USER_CSS_TEMPLATE = """\
/* Refine custom CSS.
   Rules here load after Refine's own styles on every screen Refine styles
   (home, deck overview, reviewer bar, toolbar, Statistics, Deck Options).
   Card content is never affected. Changes show on the next screen change.
   This file is kept when Refine is updated.

   Refine's colours and sizes are CSS variables (--rf-*). To change one,
   use the same selectors Refine does, for example:
     :root.refine { --rf-radius-m: 4px; }
     :root.refine.night-mode { --rf-bg: #101010; }
   Each screen also has its own class, e.g. html.rf-s-deck_browser.
*/
"""

# path -> (mtime_ns, size, style block); re-read only when the file changes
_user_cache: dict[str, tuple[int, int, str]] = {}


def user_css_text(user_files: Path) -> str:
    """The user's own CSS (user_files/user.css), or '' if there is none."""
    path = user_files / USER_CSS
    try:
        st = path.stat()
    except OSError:
        return ""
    key = str(path)
    hit = _user_cache.get(key)
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2]
    try:
        body = path.read_text("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        body = ""
    # a literal </style> would end our block early and leak the rest as page text
    body = body.replace("</style", "<\\/style")
    _user_cache[key] = (st.st_mtime_ns, st.st_size, body)
    return body


def user_css(user_files: Path) -> str:
    body = user_css_text(user_files)
    return f"<style data-refine-user>{body}</style>" if body.strip() else ""


def ensure_user_css(user_files: Path) -> Path:
    """Create user.css with a short how-to if it does not exist yet."""
    path = user_files / USER_CSS
    if not path.exists():
        user_files.mkdir(parents=True, exist_ok=True)
        path.write_text(USER_CSS_TEMPLATE, encoding="utf-8")
    return path


def clear() -> None:
    _cache.clear()
    _user_cache.clear()
