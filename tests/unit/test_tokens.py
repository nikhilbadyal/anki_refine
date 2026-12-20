"""Tests for refine.theme.tokens."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from refine.theme.palettes import ACCENTS  # noqa: E402
from refine.theme.tokens import (  # noqa: E402
    CONTRAST_RULES,
    HC_TEXT_KEYS,
    clean_font,
    contrast,
    custom_accent_pair,
    opts,
    tokens,
)

# a spread of user-picked colours, including ones that are too light, too
# dark or mid-grey for one of the themes
CUSTOM = ("#FFFF00", "#000000", "#FFFFFF", "#777777", "#00FF00", "#FF0000", "#123456", "#E0B0FF")

COLOR_KEYS = """bg surface surface-hover surface-active surface-sunken border border-strong
text text-muted text-faint accent accent-hover accent-fg accent-soft accent-text focus
new learn review again hard good easy again-soft hard-soft good-soft easy-soft
shadow-1 shadow-2 overlay primary-bg primary-fg primary-hover muted-count""".split()
OTHER_KEYS = """radius-s radius-m radius-l space-1 space-2 space-3 space-4 space-5 space-6 row-pad
font-ui font-display font-mono font-jp text-xs text-s text-m text-l text-xl text-2xl text-3xl
text-hero dur ease""".split()


class ContrastTests(unittest.TestCase):
    def test_known(self):
        self.assertAlmostEqual(contrast("#000000", "#FFFFFF"), 21.0, places=3)
        self.assertAlmostEqual(contrast("#FFF", "#000"), 21.0, places=3)
        self.assertAlmostEqual(contrast("#336699", "#336699"), 1.0, places=6)

    def test_rgba_composited(self):
        self.assertAlmostEqual(contrast("rgba(0, 0, 0, 1)", "#FFFFFF"), 21.0, places=3)
        self.assertAlmostEqual(contrast("rgba(255, 255, 255, 0.5)", "#000000"),
                               contrast("#808080", "#000000"), places=1)


class TokenTests(unittest.TestCase):
    def test_rules_all_combinations(self):
        failures = []
        for night in (False, True):
            for acc in ACCENTS:
                for dens in ("comfortable", "compact"):
                    t = tokens(night, acc, dens)
                    for fg, bg, mn in CONTRAST_RULES:
                        r = contrast(t[fg], t[bg])
                        if r < mn:
                            failures.append(
                                "night=%s %s/%s %s on %s (%s on %s) %.2f < %.1f" % (
                                    night, acc, dens, fg, bg, t[fg], t[bg], r, mn))
        self.assertEqual(failures, [], "\n".join(failures))

    def test_all_keys(self):
        for night in (False, True):
            for acc in ACCENTS:
                for dens in ("comfortable", "compact"):
                    t = tokens(night, acc, dens)
                    for k in COLOR_KEYS + OTHER_KEYS:
                        self.assertIn(k, t, (night, acc, dens, k))
                    for k in COLOR_KEYS:
                        self.assertTrue(t[k], k)

    def test_density(self):
        c = tokens(False, "jade", "comfortable")
        k = tokens(False, "jade", "compact")
        self.assertEqual(c["space-1"], k["space-1"])
        for i in range(2, 7):
            self.assertLess(int(k["space-%d" % i][:-2]), int(c["space-%d" % i][:-2]))
        self.assertEqual((c["row-pad"], k["row-pad"]), ("8px", "5px"))

    def test_fallbacks(self):
        self.assertEqual(tokens(False, "nope", "huge"),
                         tokens(False, "jade", "comfortable"))

    def test_accent_wiring(self):
        self.assertEqual(tokens(False, "blue", "comfortable")["accent"], ACCENTS["blue"].light)
        self.assertEqual(tokens(True, "blue", "comfortable")["accent"], ACCENTS["blue"].dark)
        self.assertEqual(list(ACCENTS)[0], "jade")

    def _check(self, t, label, rules=CONTRAST_RULES):
        return [
            "%s %s on %s (%s on %s) %.2f < %.1f" % (label, fg, bg, t[fg], t[bg], contrast(t[fg], t[bg]), mn)
            for fg, bg, mn in rules
            if contrast(t[fg], t[bg]) < mn
        ]

    def test_custom_accents_meet_rules(self):
        failures = []
        for hexc in CUSTOM:
            for night in (False, True):
                failures += self._check(tokens(night, hexc, "comfortable"), "%s night=%s" % (hexc, night))
        self.assertEqual(failures, [], "\n".join(failures))

    def test_custom_accent_kept_when_fine(self):
        # a colour that already works is used as is
        light, _dark = custom_accent_pair("#1E8466")
        self.assertEqual(light, "#1E8466")

    def test_high_contrast(self):
        failures = []
        surfaces = ("surface", "bg", "surface-hover", "surface-active", "surface-sunken")
        aaa = [(k, s, 7.0) for k in HC_TEXT_KEYS for s in surfaces]
        for night in (False, True):
            for acc in list(ACCENTS) + list(CUSTOM):
                t = tokens(night, acc, "comfortable", contrast_mode="high")
                failures += self._check(t, "HC %s night=%s" % (acc, night), CONTRAST_RULES + aaa)
        self.assertEqual(failures, [], "\n".join(failures))
        std = tokens(False, "jade", "comfortable")
        hc = tokens(False, "jade", "comfortable", contrast_mode="high")
        self.assertGreater(contrast(hc["text-faint"], hc["bg"]), contrast(std["text-faint"], std["bg"]))

    def test_font(self):
        self.assertIn("Hanken Grotesk", tokens(False, "jade", "comfortable")["font-ui"])
        sys_font = tokens(False, "jade", "comfortable", font="system")["font-ui"]
        self.assertTrue(sys_font.startswith("system-ui"))
        self.assertTrue(tokens(False, "jade", "comfortable", font="Atkinson Hyperlegible")["font-ui"]
                        .startswith("'Atkinson Hyperlegible', system-ui"))
        # anything that could break out of the CSS value falls back to Refine's font
        for bad in ("x'; } body { color: red", "a<b", "", None, 5, "x" * 80):
            self.assertEqual(clean_font(bad), "")
            self.assertIn("Hanken Grotesk", tokens(False, "jade", "comfortable", font=bad)["font-ui"])

    def test_opts(self):
        cfg = {"accent": "blue", "density": "compact", "contrast": "high", "font": "system"}
        self.assertEqual(tokens(True, **opts(cfg)),
                         tokens(True, "blue", "compact", contrast_mode="high", font="system"))
        self.assertEqual(tokens(True, **opts({})), tokens(True, "jade", "comfortable"))


if __name__ == "__main__":
    unittest.main()
