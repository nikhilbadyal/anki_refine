"""Tests for the user.css override (refine.assets)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from refine import assets  # noqa: E402


class UserCssTests(unittest.TestCase):
    def setUp(self):
        assets.clear()
        self.dir = Path(tempfile.mkdtemp())

    def test_missing_or_blank(self):
        self.assertEqual(assets.user_css(self.dir), "")
        (self.dir / "user.css").write_text("  \n", encoding="utf-8")
        self.assertEqual(assets.user_css(self.dir), "")

    def test_loaded_and_reloaded_on_change(self):
        f = self.dir / "user.css"
        f.write_text("a{color:red}", encoding="utf-8")
        self.assertEqual(assets.user_css(self.dir), "<style data-refine-user>a{color:red}</style>")
        f.write_text("a{color:blue}!", encoding="utf-8")
        st = f.stat()
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
        self.assertIn("color:blue", assets.user_css(self.dir))

    def test_cannot_close_style_block(self):
        (self.dir / "user.css").write_text("a{}</style><script>x()</script>", encoding="utf-8")
        out = assets.user_css(self.dir)
        self.assertEqual(out.count("</style>"), 1)
        self.assertTrue(out.endswith("</style>"))

    def test_bom_and_bad_bytes(self):
        (self.dir / "user.css").write_bytes(b"\xef\xbb\xbfa{}")
        self.assertEqual(assets.user_css_text(self.dir), "a{}")
        assets.clear()
        (self.dir / "user.css").write_bytes(b"\xff\xfe\x00bad")
        self.assertEqual(assets.user_css(self.dir), "")

    def test_ensure_creates_once(self):
        f = assets.ensure_user_css(self.dir / "sub")
        self.assertTrue(f.read_text(encoding="utf-8").startswith("/* Refine custom CSS."))
        f.write_text("mine", encoding="utf-8")
        assets.ensure_user_css(self.dir / "sub")
        self.assertEqual(f.read_text(encoding="utf-8"), "mine")


if __name__ == "__main__":
    unittest.main()
