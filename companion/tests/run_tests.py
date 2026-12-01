"""Runs the companion's off-host unit tests (no Premiere, no real plugin).

    python companion/tests/run_tests.py            # from the repo root
    npm run test:companion                          # same thing

These tests exercise the companion-side transport server against an in-process WebSocket client,
the catalog loader/search index against temporary files, and the pure helpers. Nothing here
proves a Premiere behavior - that still needs a real host test (see CLAUDE.md).
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _test_env import ensure_isolated_test_env

ensure_isolated_test_env()


def main() -> int:
    suite = unittest.defaultTestLoader.discover(str(HERE), pattern="test_*.py", top_level_dir=str(HERE))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
