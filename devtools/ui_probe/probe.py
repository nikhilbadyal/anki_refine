"""Captures full-window screenshots of Anki's screens in light and dark theme.

Results go to $REFINE_UI_OUT/<theme>_<screen>.png and $REFINE_UI_OUT/shots.json.
The probe seeds and reviews cards, so it only runs in an isolated profile.
"""

from __future__ import annotations

import importlib
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable

from aqt import gui_hooks
from aqt.qt import QApplication, QTimer

SETTLE_MS = 900
THEME_MS = 1500
STEP_TIMEOUT_MS = 30_000

Next = Callable[[], None]

_probe: Probe | None = None


def install(out_dir: str) -> None:
    global _probe
    _probe = Probe(Path(out_dir))
    _probe.register_hooks()


def _mw() -> Any:
    from aqt import mw

    return mw


class Probe:
    def __init__(self, out: Path) -> None:
        self.out = out
        out.mkdir(parents=True, exist_ok=True)
        self.t0 = time.time()
        self.r: dict[str, Any] = {"errors": [], "steps": {}, "shots": {}}
        self.waiters: dict[str, list[Callable[[], None]]] = {}
        self.started = False
        self.refine_pkg: str | None = None
        self.ctx: Any = None
        self.original_theme: Any = None

    # ------------------------------------------------------------------ util

    def err(self, where: str) -> None:
        self.r["errors"].append({"where": where, "trace": traceback.format_exc()})

    def later(self, ms: int, fn: Callable[[], None]) -> None:
        QTimer.singleShot(ms, fn)

    def fire(self, name: str) -> None:
        for cb in self.waiters.pop(name, []):
            self.later(SETTLE_MS, cb)

    def wait_for(self, name: str, cb: Callable[[], None], timeout_ms: int) -> None:
        done = {"v": False}

        def ok() -> None:
            if not done["v"]:
                done["v"] = True
                cb()

        def timeout() -> None:
            if not done["v"]:
                done["v"] = True
                self.r["errors"].append({"where": f"wait:{name}", "trace": "timeout"})
                cb()

        self.waiters.setdefault(name, []).append(ok)
        self.later(timeout_ms, timeout)

    def chain(self, steps: list[tuple[str, Callable[[Next], None]]]) -> None:
        if not steps:
            return
        (name, fn), rest = steps[0], steps[1:]
        state = {"done": False}
        started = time.time()

        def nxt() -> None:
            if state["done"]:
                return
            state["done"] = True
            self.r["steps"][name] = {"seconds": round(time.time() - started, 2)}
            self.later(SETTLE_MS, lambda: self.chain(rest))

        def timeout() -> None:
            if not state["done"]:
                self.r["errors"].append({"where": f"step:{name}", "trace": "timeout"})
                nxt()

        self.later(STEP_TIMEOUT_MS, timeout)
        try:
            fn(nxt)
        except Exception:
            self.err(f"step:{name}")
            nxt()

    # ----------------------------------------------------------------- hooks

    def register_hooks(self) -> None:
        gui_hooks.deck_browser_did_render.append(self.on_deck_browser_did_render)
        gui_hooks.overview_did_refresh.append(lambda *a: self.fire("overview_did_refresh"))
        gui_hooks.reviewer_did_show_question.append(lambda *a: self.fire("reviewer_did_show_question"))
        gui_hooks.reviewer_did_show_answer.append(lambda *a: self.fire("reviewer_did_show_answer"))

    def on_deck_browser_did_render(self, *args: Any) -> None:
        self.fire("deck_browser_did_render")
        if not self.started:
            self.started = True
            self.later(1500, self.start)

    # ------------------------------------------------------------- sequence

    def start(self) -> None:
        mw = _mw()
        base = str(getattr(mw.pm, "base", ""))
        self.r["base_folder"] = base
        if ".anki-dev" not in base.replace("\\", "/"):
            self.r["errors"].append({"where": "safety", "trace": f"refusing to run outside .anki-dev: {base}"})
            self.write()
            return
        try:
            from anki.buildinfo import version

            self.r["anki"] = version
        except Exception:
            self.err("version")
        self.find_refine()
        # REFINE_UI_CONFIG='{"contrast": "high", ...}': Refine settings for this run
        extra_cfg = os.environ.get("REFINE_UI_CONFIG")
        if extra_cfg and self.ctx is not None:
            try:
                self.ctx.config.update(json.loads(extra_cfg))
                self.r["config_override"] = json.loads(extra_cfg)
            except Exception:
                self.err("config_override")
        self.original_theme = mw.pm.theme()
        steps: list[tuple[str, Callable[[Next], None]]] = [("seed", self.step_seed), ("resize", self.step_resize)]
        for theme in ("light", "dark"):
            steps += [
                (f"{theme}:theme", lambda n, t=theme: self.step_theme(t, n)),
                (f"{theme}:deck_browser", lambda n, t=theme: self.step_deck_browser(t, n)),
                (f"{theme}:overview", lambda n, t=theme: self.step_overview(t, n)),
                (f"{theme}:reviewer_question", lambda n, t=theme: self.step_question(t, n)),
                (f"{theme}:reviewer_answer", lambda n, t=theme: self.step_answer(t, n)),
                (f"{theme}:back", self.step_back),
                (f"{theme}:typed", lambda n, t=theme: self.step_typed(t, n)),
                (f"{theme}:settings", lambda n, t=theme: self.step_settings(t, n)),
                (f"{theme}:menu", lambda n, t=theme: self.step_menu(t, n)),
                (f"{theme}:browser", lambda n, t=theme: self.step_browser(t, n)),
                (f"{theme}:narrow", lambda n, t=theme: self.step_narrow(t, n)),
                (f"{theme}:wide", lambda n, t=theme: self.step_wide(t, n)),
            ]
        steps.append(("perf", self.step_perf))
        steps.append(("deck_click", self.step_deck_click))
        steps.append(("theme_toggle", self.step_theme_toggle))
        steps.append(("subdeck", self.step_subdeck))
        steps.append(("addon_update", self.step_addon_update))
        steps.append(("stats_inline", self.step_stats_inline))
        steps.append(("diagnostics", self.step_diagnostics))
        steps.append(("goal", self.step_goal))
        steps.append(("cards", self.step_cards))
        steps.append(("study_buttons", self.step_study_buttons))
        steps.append(("congrats", self.step_congrats))
        steps.append(("stats", lambda n: self.step_window("stats", n)))
        steps.append(("deck_options", lambda n: self.step_window("deck_options", n)))
        steps.append(("finish", self.step_finish))
        # REFINE_UI_STEPS=typed,reviewer: only steps whose name contains one of
        # these (seed, resize, theme and finish always run)
        only = [s for s in os.environ.get("REFINE_UI_STEPS", "").split(",") if s]
        if only:
            keep = ("seed", "resize", "theme", "finish", "back")
            steps = [(n, f) for n, f in steps if any(k in n for k in only) or n.split(":")[-1] in keep]
            self.r["steps_only"] = only
        self.chain(steps)

    def find_refine(self) -> None:
        mw = _mw()
        try:
            for name in mw.addonManager.allAddons():
                if name.lower().startswith("refine") and "probe" not in name.lower():
                    self.refine_pkg = name
            self.r["refine_addon_folder"] = self.refine_pkg
            if self.refine_pkg:
                self.ctx = getattr(sys.modules.get(self.refine_pkg), "_ctx", None)
            self.r["refine_ctx_available"] = self.ctx is not None
        except Exception:
            self.err("find_refine")

    # ---------------------------------------------------------------- grab

    def shoot(self, theme: str, screen: str) -> None:
        mw = _mw()
        name = f"{theme}_{screen}"
        path = self.out / f"{name}.png"
        n_err = len(self.r["errors"])
        entry: dict[str, Any] = {"file": path.name}
        try:
            # mw.grab() renders the webviews too; screen.grabWindow is opt-in
            # (REFINE_UI_GRAB=screen) because it captures whatever is on screen.
            if os.environ.get("REFINE_UI_GRAB") == "screen":
                img = mw.screen().grabWindow(int(mw.winId())).toImage()
                method = "screen.grabWindow"
            else:
                img = mw.grab().toImage()
                method = "mw.grab"
            img.save(str(path), "PNG")
            entry.update(method=method, size=[img.width(), img.height()])
        except Exception:
            self.err(f"shoot:{name}")
        entry["new_errors"] = self.r["errors"][n_err:]
        self.r["shots"][name] = entry

    # ---------------------------------------------------------------- steps

    def step_seed(self, nxt: Next) -> None:
        mw = _mw()
        col = mw.col
        seed: dict[str, Any] = {}
        if os.environ.get("REFINE_UI_NOSEED") == "1":
            # restored real collection: leave it as it is
            seed["skipped"] = "REFINE_UI_NOSEED"
            self.r["seed"] = seed
            nxt()
            return
        if col.decks.id_for_name("M0 Probe"):
            seed["skipped"] = "already seeded"
        else:
            parent = col.decks.id("M0 Probe")
            child = col.decks.id("M0 Probe::Child")
            col.decks.id("M0 Empty")
            model = col.models.by_name("Basic") or col.models.all()[0]

            def add(did: int, front: str, back: str) -> Any:
                note = col.new_note(model)
                note.fields[0] = front
                note.fields[1] = back
                col.add_note(note, did)
                return note

            add(parent, "<ruby>日本<rt>にほん</rt></ruby>語", "Japanese")
            add(parent, "Parent card 2", "back")
            add(parent, "Parent card 3", "back")
            add(parent, "Parent card 4", "back")
            add(parent, "Parent card 5", "back")
            add(child, "Child card 1", "back")
            add(child, "Child card 2", "back")
            review = add(child, "Child review card", "back")
            try:
                col.sched.set_due_date([c.id for c in review.cards()], "0")
                seed["review_due"] = True
            except Exception:
                self.err("seed:set_due_date")
            try:
                fid = col.decks.new_filtered("M0 Filtered")
                deck = col.decks.get(fid)
                deck["terms"] = [['"deck:M0 Probe::Child" "front:Child card 2"', 10, 0]]
                col.decks.save(deck)
                col.sched.rebuild_filtered_deck(fid)
                seed["filtered"] = True
            except Exception:
                self.err("seed:filtered")
            col.decks.select(parent)
            seed["created"] = True
        self.r["seed"] = seed
        self.wait_for("deck_browser_did_render", nxt, 10_000)
        mw.deckBrowser.refresh()

    def step_resize(self, nxt: Next) -> None:
        mw = _mw()
        mw.showNormal()
        mw.resize(1280, 820)
        nxt()

    def step_theme(self, theme: str, nxt: Next) -> None:
        from aqt.theme import Theme

        _mw().set_theme(Theme.LIGHT if theme == "light" else Theme.DARK)
        self.later(THEME_MS, nxt)

    def step_deck_browser(self, theme: str, nxt: Next) -> None:
        mw = _mw()

        def hover(sel: str) -> None:
            mw.web.eval(f"(function(){{var e=document.querySelector({json.dumps(sel)});"
                        "if(e) e.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}));})()")

        def go() -> None:
            self.shoot(theme, "deck_browser")
            # hover tips on the Activity and Next 7 days panels (panels fill in late)
            self.later(1500, tip_activity)

        def tip_activity() -> None:
            hover(".rf-heat i:last-child")
            self.later(400, lambda: (self.shoot(theme, "tip_activity"), hover(".rf-bars .rf-bar-col:nth-child(2)"),
                                     self.later(400, tip_forecast)))

        def tip_forecast() -> None:
            self.shoot(theme, "tip_forecast")
            hover("body")
            nxt()

        self.wait_for("deck_browser_did_render", go, 10_000)
        mw.deckBrowser.refresh()

    def step_overview(self, theme: str, nxt: Next) -> None:
        mw = _mw()
        probe_deck = mw.col.decks.id_for_name("M0 Probe")
        if probe_deck:
            mw.col.decks.select(probe_deck)
        else:
            # real collection: the first top-level deck with cards waiting
            for node in mw.col.sched.deck_due_tree().children:
                if node.new_count + node.learn_count + node.review_count:
                    mw.col.decks.select(node.deck_id)
                    break

        def go() -> None:
            self.shoot(theme, "overview")
            nxt()

        self.wait_for("overview_did_refresh", go, 10_000)
        mw.moveToState("overview")

    def step_question(self, theme: str, nxt: Next) -> None:
        mw = _mw()

        def go() -> None:
            self.shoot(theme, "reviewer_question")
            nxt()

        self.wait_for("reviewer_did_show_question", go, 10_000)
        mw.moveToState("review")

    def step_answer(self, theme: str, nxt: Next) -> None:
        mw = _mw()

        def go() -> None:
            self.shoot(theme, "reviewer_answer")
            nxt()

        self.wait_for("reviewer_did_show_answer", go, 10_000)
        mw.reviewer.bottom.web.eval('pycmd("ans")')

    # Typed answer and audio button (the cards.controls layer). Seeds one
    # "Basic (type in the answer)" note with a [sound:] tag (the file need not
    # exist: Anki still draws the replay button), types a near miss and shows
    # the answer. The card is never answered, so both themes see it.
    def step_typed(self, theme: str, nxt: Next) -> None:
        mw = _mw()
        col = mw.col
        out = self.r.setdefault("typed", {})
        try:
            did = col.decks.id_for_name("M0 Typed")
            if not did:
                did = col.decks.id("M0 Typed")
                model = col.models.by_name("Basic (type in the answer)")
                note = col.new_note(model)
                note.fields[0] = "Capital of France? [sound:refine-probe.mp3]"
                note.fields[1] = "Paris"
                col.add_note(note, did)
            col.decks.select(did)
        except Exception:
            self.err("typed:seed")
            nxt()
            return

        def done() -> None:
            parent = col.decks.id_for_name("M0 Probe")
            if parent:
                col.decks.select(parent)
            self.wait_for("deck_browser_did_render", nxt, 10_000)
            mw.moveToState("deckBrowser")

        def on_answer() -> None:
            mw.web.grab().save(str(self.out / f"{theme}_typed_answer.png"), "PNG")
            js = ("(function(){var c=document.querySelector('code#typeans');"
                  "var g=document.querySelector('.typeGood');"
                  "return JSON.stringify({html:document.documentElement.className,"
                  "code: c ? getComputedStyle(c).borderRadius : null,"
                  "good: g ? getComputedStyle(g).backgroundColor : null});})()")
            mw.web.evalWithCallback(js, lambda v: (out.__setitem__(theme + "_answer", v), done()))

        def on_question() -> None:
            def typed(_: Any) -> None:
                mw.web.grab().save(str(self.out / f"{theme}_typed_question.png"), "PNG")
                self.wait_for("reviewer_did_show_answer", on_answer, 10_000)
                mw.reviewer.bottom.web.eval('pycmd("ans")')

            mw.web.evalWithCallback(
                "(function(){var i=document.getElementById('typeans');if(i){i.value='Pariss';i.focus();}"
                "var b=document.querySelector('.replay-button svg circle');"
                "return JSON.stringify({input: !!i, circle: b ? getComputedStyle(b).fill : null});})()",
                lambda v: (out.__setitem__(theme + "_question", v), self.later(400, lambda: typed(v))),
            )

        self.wait_for("reviewer_did_show_question", on_question, 10_000)
        mw.moveToState("review")

    # Opt-in card layer: furigana hidden on the question, shown on the answer.
    def step_cards(self, nxt: Next) -> None:
        mw = _mw()
        out: dict[str, Any] = {}
        self.r["cards_layer"] = out
        if self.ctx is None or not mw.col.decks.id_for_name("M0 Probe"):
            out["skipped"] = "needs Refine _ctx and the seeded M0 Probe deck"
            nxt()
            return
        probe_js = (
            "(function(){var rt=document.querySelector('#qa rt');"
            "return JSON.stringify({html:document.documentElement.className,"
            "rt: rt ? getComputedStyle(rt).visibility : null});})()"
        )
        self.ctx.config.update({"cards.japanese": True, "cards.furigana_hover": True})
        mw.col.decks.select(mw.col.decks.id_for_name("M0 Probe"))

        def on_question() -> None:
            mw.web.grab().save(str(self.out / "cards_question.png"), "PNG")

            def got(v: Any) -> None:
                out["question"] = json.loads(v) if isinstance(v, str) else v
                self.wait_for("reviewer_did_show_answer", on_answer, 10_000)
                mw.reviewer.bottom.web.eval('pycmd("ans")')

            mw.web.evalWithCallback(probe_js, got)

        def on_answer() -> None:
            mw.web.grab().save(str(self.out / "cards_answer.png"), "PNG")

            def got(v: Any) -> None:
                out["answer"] = json.loads(v) if isinstance(v, str) else v
                self.ctx.config.update({"cards.japanese": False, "cards.furigana_hover": False})
                self.wait_for("deck_browser_did_render", nxt, 10_000)
                mw.moveToState("deckBrowser")

            mw.web.evalWithCallback(probe_js, got)

        self.wait_for("reviewer_did_show_question", on_question, 10_000)
        mw.moveToState("review")

    # Refine's own actions: the hero and per-row Study buttons must open the
    # reviewer on the right deck (pycmd bridge -> set_current_deck -> review).
    def step_study_buttons(self, nxt: Next) -> None:
        mw = _mw()
        out: dict[str, Any] = {}
        self.r["study_buttons"] = out

        def record(key: str, then: Next) -> None:
            out[key] = {
                "state": mw.state,
                "current_deck": mw.col.decks.name(mw.col.decks.get_current_id()),
            }
            self.wait_for("deck_browser_did_render", then, 10_000)
            mw.moveToState("deckBrowser")

        def click(selector: str, key: str, then: Next) -> None:
            js = (
                "(function(){var b=document.querySelector(%s);"
                "if(!b) return null; var row=b.closest('tr');"
                "var name=row ? row.querySelector('a.deck').textContent : null; b.click(); return name;})()"
                % json.dumps(selector)
            )

            # register the wait before clicking: the reviewer can show its
            # first card before the click's JS callback returns
            state = {"done": False}

            def once() -> None:
                if not state["done"]:
                    state["done"] = True
                    record(key, then)

            def clicked(name: Any) -> None:
                out[key + "_target"] = name
                if name is None and "hero" not in key and not state["done"]:
                    state["done"] = True
                    out[key] = {"error": "button not found"}
                    then()

            self.wait_for("reviewer_did_show_question", once, 8_000)
            mw.web.evalWithCallback(js, clicked)

        def hero() -> None:
            click(".rf-hero .rf-btn-primary", "hero", row)

        def row() -> None:
            # last deck row that has cards waiting (a different deck than the hero's)
            click("tr.deck.rf-has-due:not(.current) .rf-row-study", "row", nxt)

        self.wait_for("deck_browser_did_render", hero, 10_000)
        mw.moveToState("deckBrowser")

    # The "finished this deck" screen (SvelteKit page in the overview).
    def step_congrats(self, nxt: Next) -> None:
        mw = _mw()
        did = mw.col.decks.id_for_name("M0 Empty")
        if not did:
            self.r["shots"]["congrats"] = {"skipped": "no M0 Empty deck"}
            nxt()
            return

        def answered_some() -> None:
            mw.col.decks.select(did)
            mw.moveToState("overview")
            self.later(4000, shoot)

        # answer a few cards first (seeded profile only) so the session
        # summary has something to show
        answers = {"left": 3}

        def answer_next() -> None:
            if answers["left"] <= 0 or mw.state != "review":
                answered_some()
                return
            answers["left"] -= 1
            self.wait_for("reviewer_did_answer_card", answer_next, 8000)
            self.wait_for("reviewer_did_show_answer", lambda: mw.reviewer.bottom.web.eval('pycmd("ease3")'), 8000)
            mw.reviewer.bottom.web.eval('pycmd("ans")')

        def shoot() -> None:
            for theme in ("light", "dark"):
                pass
            self.shoot("dark" if mw.pm.theme() else "light", "congrats")
            mw.web.evalWithCallback(
                "(function(){var e=document.querySelector('.rf-session');return e?e.textContent:null;})()",
                lambda v: self.r.__setitem__("session_summary", v),
            )
            self.wait_for("deck_browser_did_render", nxt, 10_000)
            mw.moveToState("deckBrowser")

        probe = mw.col.decks.id_for_name("M0 Probe")
        if probe:
            mw.col.decks.select(probe)
            self.wait_for("reviewer_did_show_question", answer_next, 8000)
            mw.moveToState("review")
        else:
            answered_some()

    # Separate SvelteKit windows: Statistics and Deck Options.
    def step_window(self, which: str, nxt: Next) -> None:
        mw = _mw()
        theme = "dark" if mw.pm.theme() == 2 else "light"
        name = f"{theme}_{which}"
        before = set(id(w) for w in QApplication.topLevelWidgets())
        try:
            if which == "stats":
                mw.onStats()
            else:
                from aqt.deckoptions import display_options_for_deck_id

                display_options_for_deck_id(mw.col.decks.get_current_id())
        except Exception:
            self.err(f"open:{name}")
            nxt()
            return

        def grab() -> None:
            new = [
                w for w in QApplication.topLevelWidgets()
                if id(w) not in before and w.isVisible() and w is not mw
            ]
            if not new:
                self.r["shots"][name] = {"error": "window not found"}
            else:
                win = new[0]
                try:
                    win.resize(1100, 760)
                    self.later(600, lambda: finish(win))
                    return
                except Exception:
                    self.err(f"shoot:{name}")
            nxt()

        def finish(win: Any) -> None:
            try:
                win.grab().save(str(self.out / f"{name}.png"), "PNG")
                self.r["shots"][name] = {"file": f"{name}.png", "class": type(win).__name__}
            except Exception:
                self.err(f"shoot:{name}")
            try:
                win.close()
            except Exception:
                self.err(f"close:{name}")
            self.later(1200, nxt)

        self.later(4000, grab)

    # Daily goal: setting it through Refine's config refreshes the home screen
    # and the Today panel shows progress towards it.
    def step_goal(self, nxt: Next) -> None:
        mw = _mw()
        out: dict[str, Any] = {}
        self.r["daily_goal"] = out
        if self.ctx is None:
            out["skipped"] = "no _ctx"
            nxt()
            return

        def read() -> None:
            js = "(function(){var e=document.querySelector('[data-rf-fill=\"rf-today\"]');return e?e.innerText:null;})()"

            def got(v: Any) -> None:
                out["today_text"] = v
                theme = "dark" if mw.pm.theme() == 2 else "light"
                self.shoot(theme, "goal")
                self.ctx.config.set("daily_goal", 0)
                self.wait_for("deck_browser_did_render", nxt, 10_000)

            mw.web.evalWithCallback(js, got)

        def rendered() -> None:
            self.later(1500, read)  # panel data arrives from a background query

        if mw.state != "deckBrowser":
            mw.moveToState("deckBrowser")
        self.wait_for("deck_browser_did_render", rendered, 10_000)
        self.ctx.config.set("daily_goal", 10)

    def step_diagnostics(self, nxt: Next) -> None:
        name = "diagnostics"
        if self.ctx is None or not self.refine_pkg:
            self.r["shots"][name] = {"skipped": "no _ctx"}
            nxt()
            return
        mod = importlib.import_module(f"{self.refine_pkg}.ui.menu")

        def grab() -> None:
            dlg = next((w for w in QApplication.topLevelWidgets()
                        if w.objectName() == "RefineDiagnostics" and w.isVisible()), None)
            if dlg is None:
                self.r["shots"][name] = {"error": "RefineDiagnostics not found"}
            else:
                try:
                    dlg.grab().save(str(self.out / f"{name}.png"), "PNG")
                    from aqt.qt import QPlainTextEdit

                    text = dlg.findChild(QPlainTextEdit)
                    self.r["shots"][name] = {
                        "file": f"{name}.png",
                        "report_head": text.toPlainText()[:600] if text else None,
                    }
                except Exception:
                    self.err(f"shoot:{name}")
                dlg.close()
            self.later(SETTLE_MS, nxt)

        mod._open_diagnostics(self.ctx)
        self.later(800, grab)

    # Sidebar shell: Stats inside the main window, from the sidebar and from
    # the "T" shortcut, with no separate window.
    def step_stats_inline(self, nxt: Next) -> None:
        mw = _mw()
        out: dict[str, Any] = {}
        self.r["stats_inline"] = out
        before = {id(w) for w in QApplication.topLevelWidgets() if w.isVisible()}

        def windows() -> list[str]:
            out_w = []
            for w in QApplication.topLevelWidgets():
                if w.isVisible() and id(w) not in before and w is not mw:
                    text = w.text() if hasattr(w, "text") else ""
                    out_w.append(f"{type(w).__name__}: {text}"[:300])
            return out_w

        def via_sidebar() -> None:
            mw.web.eval("pycmd('refine:sidebar:go:stats')")
            self.later(4000, after_sidebar)

        def after_sidebar() -> None:
            from aqt.webview import AnkiWebView

            views = [w for w in mw.findChildren(AnkiWebView) if w.isVisible() and getattr(w, "_refine_shell", False)]
            out["sidebar"] = {"state": mw.state, "new_windows": windows(),
                              "stats_view_visible": bool(views),
                              "stats_url": views[0].url().toString() if views else None,
                              "main_web_visible": mw.web.isVisible(),
                              "toolbar_height": mw.toolbarWeb.height(), "bottom_visible": mw.bottomWeb.isVisible()}
            theme = "dark" if mw.pm.theme() == 2 else "light"
            self.shoot(theme, "stats_inline")
            # layout check: anything wider than the viewport (cut-off charts)
            js = ("(function(){var vw=document.documentElement.clientWidth,o=[];"
                  "document.querySelectorAll('body *').forEach(function(e){var r=e.getBoundingClientRect();"
                  "if(r.right>vw+1&&o.length<8){var cs=getComputedStyle(e);o.push([e.tagName,e.className.toString().slice(0,60),"
                  "Math.round(r.left),Math.round(r.right),cs.width,cs.maxWidth,cs.display,cs.gridTemplateColumns].join(' | '))}});"
                  "return JSON.stringify({vw:vw,scrollW:document.documentElement.scrollWidth,overflow:o});})()")

            def got(v: Any) -> None:
                out["layout"] = json.loads(v) if isinstance(v, str) else v
                self.wait_for("deck_browser_did_render", via_key, 10_000)
                mw.moveToState("deckBrowser")

            views[0].evalWithCallback(js, got) if views else got(None)

        def via_key() -> None:
            from aqt.qt import QShortcut

            hits = [sc for sc in mw.findChildren(QShortcut) if sc.key().toString() == "T"]
            out["t_shortcuts"] = len(hits)
            for sc in hits[:1]:
                sc.activated.emit()
            self.later(4000, after_key)

        def after_key() -> None:
            out["key"] = {"state": mw.state, "new_windows": windows()}
            self.wait_for("deck_browser_did_render", nxt, 10_000)
            mw.moveToState("deckBrowser")
            out["back_bottom_visible"] = mw.bottomWeb.isVisible()

        if mw.state != "deckBrowser":
            self.wait_for("deck_browser_did_render", via_sidebar, 10_000)
            mw.moveToState("deckBrowser")
        else:
            via_sidebar()

    # Click on a deck name: selects it and stays on Home; double-click opens
    # the overview; Esc on the overview returns Home.
    def step_deck_click(self, nxt: Next) -> None:
        """Click anywhere on a row selects it (headline shows that deck);
        clicking empty space deselects (all decks); the info button opens the
        overview; Esc returns Home."""
        mw = _mw()
        out: dict[str, Any] = {}
        self.r["deck_click"] = out
        hero_js = ("(function(){var h=document.querySelector('.rf-hero');if(!h)return null;"
                   "return JSON.stringify({scope:(h.querySelector('.rf-hero-scope')||{}).textContent,"
                   "title:(h.querySelector('.rf-hero-title')||{}).textContent,"
                   "action:(h.querySelector('.rf-hero-action')||{}).textContent,"
                   "selected:(document.querySelector('tr.deck.rf-selected a.deck')||{}).textContent||null});})()")

        def read(key: str, then: Next) -> None:
            def got(v: Any) -> None:
                out[key] = {"state": mw.state, "hero": json.loads(v) if isinstance(v, str) else v,
                            "anki_current": mw.col.decks.name(mw.col.decks.get_current_id())}
                then()
            self.later(800, lambda: mw.web.evalWithCallback(hero_js, got))

        def start() -> None:
            read("initial", click_row)

        def click_row() -> None:
            # click the counts cell of a row with cards (not the name link)
            mw.web.eval("(function(){var td=document.querySelector('tr.deck.rf-has-due td[align=end]');"
                        "if(td) td.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));})()")
            read("after_row_click", shot)

        def shot() -> None:
            theme = "dark" if mw.pm.theme() == 2 else "light"
            self.shoot(theme, "deck_selected")
            mw.web.eval("document.querySelector('.rf-side, body').dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}))")
            read("after_click_elsewhere", info)

        def info() -> None:
            mw.web.eval("(function(){var b=document.querySelector('tr.deck .rf-row-info');if(b) b.click();})()")
            self.later(2000, after_info)

        def after_info() -> None:
            out["after_info_button"] = {"state": mw.state}
            mw.web.eval("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
            self.later(2000, after_esc)

        def after_esc() -> None:
            out["after_escape"] = {"state": mw.state}
            if mw.state != "deckBrowser":
                self.wait_for("deck_browser_did_render", nxt, 10_000)
                mw.moveToState("deckBrowser")
            else:
                nxt()

        if mw.state != "deckBrowser":
            self.wait_for("deck_browser_did_render", start, 10_000)
            mw.moveToState("deckBrowser")
        else:
            start()

    # Navigation timing: action -> page painted, Refine on vs off (same
    # session), plus the resources each page load fetches.
    def step_perf(self, nxt: Next) -> None:
        mw = _mw()
        out: dict[str, Any] = {"runs": []}
        self.r["perf"] = out
        if self.ctx is None:
            nxt()
            return
        res_js = ("JSON.stringify((function(){var n=performance.getEntriesByType('navigation')[0]||{};"
                  "var rs=performance.getEntriesByType('resource');"
                  "return {dcl:Math.round(n.domContentLoadedEventEnd||0),load:Math.round(n.loadEventEnd||0),"
                  "count:rs.length,total:Math.round(rs.reduce(function(a,e){return a+e.duration},0)),"
                  "slow:rs.filter(function(e){return e.duration>15}).map(function(e){return e.name.split('/').slice(-2).join('/')+':'+Math.round(e.duration)})};})())")
        plan = []
        for mode in ("refine", "stock"):
            for i in range(4):
                plan.append((mode, "overview"))
                plan.append((mode, "deckBrowser"))

        def run(idx: int) -> None:
            if idx >= len(plan):
                self.ctx.config.set("enabled", True)
                self.wait_for("deck_browser_did_render", nxt, 10_000)
                mw.moveToState("deckBrowser")
                return
            mode, target = plan[idx]
            want = mode == "refine"
            if self.ctx.config.get().get("enabled") != want:
                self.ctx.config.set("enabled", want)
            hook = "overview_did_refresh" if target == "overview" else "deck_browser_did_render"
            t0 = time.perf_counter()

            def rendered() -> None:
                t_render = time.perf_counter() - t0

                def painted(_v: Any) -> None:
                    t_paint = time.perf_counter() - t0

                    def got(v: Any) -> None:
                        out["runs"].append({"mode": mode, "to": target,
                                            "render_ms": round(t_render * 1000), "paint_ms": round(t_paint * 1000),
                                            "page": json.loads(v) if isinstance(v, str) else v})
                        self.later(300, lambda: run(idx + 1))

                    mw.web.evalWithCallback(res_js, got)

                mw.web.evalWithCallback("1", painted)

            # wait_for adds SETTLE_MS before calling back; record the hook time directly instead
            done = {"v": False}

            def on_hook(*_a: Any) -> None:
                if not done["v"]:
                    done["v"] = True
                    getattr(gui_hooks, hook).remove(on_hook)
                    rendered()

            getattr(gui_hooks, hook).append(on_hook)
            if target == "overview":
                mw.moveToState("overview")
            else:
                mw.moveToState("deckBrowser")

        if mw.state != "deckBrowser":
            self.wait_for("deck_browser_did_render", lambda: run(0), 10_000)
            mw.moveToState("deckBrowser")
        else:
            run(0)

    def step_back(self, nxt: Next) -> None:
        mw = _mw()
        self.wait_for("deck_browser_did_render", nxt, 10_000)
        mw.moveToState("deckBrowser")

    def step_settings(self, theme: str, nxt: Next) -> None:
        name = f"{theme}_settings"
        if self.ctx is None or not self.refine_pkg:
            self.r["shots"][name] = {"skipped": "Refine add-on exposes no _ctx"}
            nxt()
            return
        mod = importlib.import_module(f"{self.refine_pkg}.ui.settings_dialog")

        def grab() -> None:
            dlg = None
            for w in QApplication.topLevelWidgets():
                if w.objectName() == "RefineSettings" and w.isVisible():
                    dlg = w
            if dlg is None:
                self.r["shots"][name] = {"error": "RefineSettings dialog not found"}
            else:
                try:
                    dlg.grab().save(str(self.out / f"{name}.png"), "PNG")
                    self.r["shots"][name] = {"file": f"{name}.png", "method": "dialog.grab"}
                except Exception:
                    self.err(f"shoot:{name}")
                dlg.close()
            self.later(SETTLE_MS, nxt)

        self.later(800, grab)
        mod.open_settings(self.ctx)

    # Qt-side styling (QSS): an open Tools menu and the card browser window.
    def step_menu(self, theme: str, nxt: Next) -> None:
        from aqt.qt import QPoint

        mw = _mw()
        name = f"{theme}_menu_tools"
        menu = mw.form.menuTools

        def grab() -> None:
            try:
                menu.grab().save(str(self.out / f"{name}.png"), "PNG")
                self.r["shots"][name] = {"file": f"{name}.png", "method": "menu.grab"}
            except Exception:
                self.err(f"shoot:{name}")
            menu.hide()
            self.later(SETTLE_MS, nxt)

        menu.popup(mw.mapToGlobal(QPoint(150, 24)))
        self.later(700, grab)

    def step_browser(self, theme: str, nxt: Next) -> None:
        import aqt

        mw = _mw()
        name = f"{theme}_browser"
        browser = aqt.dialogs.open("Browser", mw)

        def grab() -> None:
            try:
                browser.resize(1280, 760)
                browser.grab().save(str(self.out / f"{name}.png"), "PNG")
                self.r["shots"][name] = {"file": f"{name}.png", "method": "browser.grab"}
            except Exception:
                self.err(f"shoot:{name}")
            try:
                browser.close()
            except Exception:
                self.err(f"close:{name}")
            self.later(1500, nxt)

        self.later(2500, grab)

    def step_narrow(self, theme: str, nxt: Next) -> None:
        mw = _mw()
        mw.resize(900, 700)

        def go() -> None:
            self.shoot(theme, "deck_browser_narrow")
            mw.resize(1280, 820)
            nxt()

        self.wait_for("deck_browser_did_render", go, 10_000)
        mw.deckBrowser.refresh()

    def step_addon_update(self, nxt: Next) -> None:
        """Anki updates an add-on by renaming its user_files folder (Windows
        fails if any file inside is held open). Run Anki's own backup and
        restore steps against the running add-on."""
        mw = _mw()
        out: dict[str, Any] = {}
        self.r["addon_update"] = out
        am = mw.addonManager
        pkg = self.refine_pkg
        out["package"] = pkg
        try:
            if self.ctx is not None:
                self.ctx.log.info("probe: before update test")
            am.backupUserFiles(pkg)
            out["backup"] = "ok"
            if self.ctx is not None:
                self.ctx.log.info("probe: logging while the folder is renamed")
            am.restoreUserFiles(pkg)
            out["restore"] = "ok"
            if self.ctx is not None:
                self.ctx.log.info("probe: after update test")
        except Exception as e:
            out["error"] = repr(e)
        nxt()

    def step_subdeck(self, nxt: Next) -> None:
        """Expanding a deck re-renders Home; the subdeck rows must then be
        clickable (select) like any other row."""
        mw = _mw()
        out: dict[str, Any] = {}
        self.r["subdeck"] = out
        state_js = ("(function(){var rows=[].map.call(document.querySelectorAll('tr.deck'),function(r){"
                    "var c=r.querySelector('a.collapse');return {id:r.id,name:(r.querySelector('a.deck')||{}).textContent,"
                    "depth:r.dataset.rfDepth,done:!!r.dataset.rfDone,sel:r.classList.contains('rf-selected'),"
                    "chev:c?c.className:null}});"
                    "var h=document.querySelector('.rf-hero-scope');"
                    "return JSON.stringify({rows:rows,hero:h?h.textContent:null});})()")

        def read(key: str, then: Next) -> None:
            def got(v: Any) -> None:
                out[key] = json.loads(v) if isinstance(v, str) else v
                then()
            self.later(1200, lambda: mw.web.evalWithCallback(state_js, got))

        def start() -> None:
            read("initial", expand)

        def expand() -> None:
            mw.web.eval("(function(){var a=document.querySelector('tr.deck a.collapse.rf-closed')||"
                        "document.querySelector('tr.deck a.collapse');if(a) a.click();})()")
            read("after_expand", click_child)

        def click_child() -> None:
            self.shoot("light" if mw.pm.theme() != 2 else "dark", "subdeck_expanded")
            # a real click on the NAME link of the subdeck (the common way to click a deck)
            mw.web.eval("(function(){var rows=document.querySelectorAll('tr.deck');"
                        "var r=[].filter.call(rows,function(x){return (x.dataset.rfDepth||'0')!=='0'})[0];"
                        "var a=r&&r.querySelector('a.deck'); if(a) a.click();})()")
            read("after_child_name_click", then_top)

        def then_top() -> None:
            mw.web.eval("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
            self.later(500, lambda: (mw.web.eval("(function(){var a=document.querySelector('tr.deck a.deck');if(a) a.click();})()"),
                                     read("after_top_name_click", collapse_back)))

        def collapse_back() -> None:
            mw.web.eval("(function(){var a=document.querySelector('tr.deck a.collapse.rf-open');if(a) a.click();})()")
            self.later(1500, nxt)

        if mw.state != "deckBrowser":
            self.wait_for("deck_browser_did_render", start, 10_000)
            mw.moveToState("deckBrowser")
        else:
            start()

    def step_theme_toggle(self, nxt: Next) -> None:
        """The sidebar's Dark/Light mode button flips Anki's theme; a second
        click flips it back."""
        from aqt.theme import theme_manager

        mw = _mw()
        out: dict[str, Any] = {"before_night": theme_manager.night_mode}
        self.r["theme_toggle"] = out
        click = "(function(){var b=document.querySelector('.rf-theme-toggle');if(b) b.click();return !!b;})()"

        def first() -> None:
            mw.web.evalWithCallback(click, lambda found: (out.__setitem__("button_found", found),
                                                          self.later(2500, after_first)))

        def after_first() -> None:
            out["after_first_night"] = theme_manager.night_mode
            self.shoot("dark" if theme_manager.night_mode else "light", "theme_toggled")
            mw.web.evalWithCallback(click, lambda _: self.later(2500, after_second))

        def after_second() -> None:
            out["after_second_night"] = theme_manager.night_mode
            nxt()

        if mw.state != "deckBrowser":
            self.wait_for("deck_browser_did_render", lambda: self.later(800, first), 10_000)
            mw.moveToState("deckBrowser")
        else:
            first()

    def step_wide(self, theme: str, nxt: Next) -> None:
        """Full-screen sizes: Home at 1920 and 2560 wide, overview and Stats at 1920."""
        mw = _mw()

        def home(w: int, h: int, then: Next) -> None:
            mw.resize(w, h)
            self.wait_for("deck_browser_did_render", lambda: self.later(1500, lambda: (
                self.shoot(theme, f"deck_browser_{w}"), then())), 10_000)
            mw.deckBrowser.refresh()

        def overview() -> None:
            mw.resize(1920, 1040)

            def go() -> None:
                self.later(1500, lambda: (self.shoot(theme, "overview_1920"), stats()))

            self.wait_for("overview_did_refresh", go, 10_000)
            mw.moveToState("overview")

        def stats() -> None:
            mw.web.eval("pycmd('refine:sidebar:go:stats')")
            self.later(4000, lambda: (self.shoot(theme, "stats_1920"), back()))

        def back() -> None:
            mw.resize(1280, 820)
            self.wait_for("deck_browser_did_render", nxt, 10_000)
            mw.moveToState("deckBrowser")

        home(2560, 1400, lambda: home(1920, 1040, overview))

    def step_finish(self, nxt: Next) -> None:
        mw = _mw()
        try:
            mw.set_theme(self.original_theme)
        except Exception:
            self.err("restore_theme")
        if self.ctx is not None:
            try:
                self.r["refine_guard_errors"] = list(self.ctx.guard.errors())
            except Exception:
                self.err("guard.errors")
        self.write()
        (self.out / "ui_done").write_text("1")
        nxt()
        if os.environ.get("REFINE_UI_AUTOQUIT") == "1":
            mw.close()

    def write(self) -> None:
        self.r["seconds"] = round(time.time() - self.t0, 1)
        (self.out / "shots.json").write_text(
            json.dumps(self.r, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
        )
