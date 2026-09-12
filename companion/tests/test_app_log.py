"""app_log: an error log in the DEV build only; the release build writes nothing."""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path


class AppLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._previous_dir = os.environ.get("FX_PALETTE_LOG_DIR")
        os.environ["FX_PALETTE_LOG_DIR"] = self.tmp.name
        import app_log
        self.log = importlib.reload(app_log)

    def tearDown(self):
        sys.__dict__.pop("frozen", None)
        if self._previous_dir is None:
            os.environ.pop("FX_PALETTE_LOG_DIR", None)
        else:
            os.environ["FX_PALETTE_LOG_DIR"] = self._previous_dir
        importlib.reload(self.log)
        self.tmp.cleanup()

    def _path(self):
        return Path(self.tmp.name) / "fxpalette.log"

    def test_dev_build_writes_the_exception_with_context_and_traceback(self):
        try:
            raise ValueError("boom")
        except ValueError as exc:
            self.log.log_exception("Loading the catalog", exc)
        text = self._path().read_text(encoding="utf-8")
        self.assertIn("[ERROR] Loading the catalog: boom", text)
        self.assertIn("Traceback", text)
        self.assertIn("ValueError", text)

    def test_warning_is_written_with_its_level(self):
        self.log.log_warning("System tray unavailable")
        self.assertIn("[WARN] System tray unavailable", self._path().read_text(encoding="utf-8"))

    def test_log_is_capped_and_keeps_the_newest_lines(self):
        self.log.MAX_LOG_BYTES = 2048
        for index in range(200):
            self.log.log_warning(f"line {index:04d} " + "x" * 40)
        text = self._path().read_text(encoding="utf-8")
        self.assertLessEqual(self._path().stat().st_size, 2048)
        self.assertIn("line 0199", text)
        self.assertNotIn("line 0000", text)

    def test_release_build_writes_nothing(self):
        sys.frozen = True
        self.log = importlib.reload(self.log)
        self.assertFalse(self.log.DEV_BUILD)
        self.assertIsNone(self.log.LOG_FILE)
        self.log.log_warning("must not be written")
        try:
            raise RuntimeError("x")
        except RuntimeError as exc:
            self.log.log_exception("context", exc)
        self.assertFalse(self._path().exists())


if __name__ == "__main__":
    unittest.main()
