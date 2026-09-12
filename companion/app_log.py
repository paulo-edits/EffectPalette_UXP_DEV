"""The companion's error log -- written in the DEV build only.

Running from source (`python app.py`) appends errors and warnings to
companion/data/fxpalette.log, capped at MAX_LOG_BYTES (the oldest half is dropped when a write
would pass the cap). The installed build (PyInstaller, sys.frozen) writes nothing at all.
FX_PALETTE_LOG_DIR overrides the folder; the off-host tests point it at a temporary directory.
"""

from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

MAX_LOG_BYTES = 256 * 1024
DEV_BUILD = not getattr(sys, "frozen", False)


def _log_dir() -> Path:
    override = os.environ.get("FX_PALETTE_LOG_DIR")
    return Path(override) if override else Path(__file__).resolve().parent / "data"


LOG_FILE: Path | None = _log_dir() / "fxpalette.log" if DEV_BUILD else None


def _append(text: str) -> None:
    if LOG_FILE is None:
        return
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        try:
            size = LOG_FILE.stat().st_size
        except OSError:
            size = 0
        if size + len(text.encode("utf-8")) > MAX_LOG_BYTES:
            with LOG_FILE.open("rb") as source:
                source.seek(max(0, size - MAX_LOG_BYTES // 2))
                tail = source.read()
            newline = tail.find(b"\n")
            LOG_FILE.write_bytes(tail[newline + 1:] if newline >= 0 else b"")
        with LOG_FILE.open("a", encoding="utf-8") as handle:
            handle.write(text)
    except Exception:
        pass  # logging must never take the app down


def _line(level: str, message: str) -> str:
    return f"{datetime.now().astimezone().isoformat(timespec='seconds')} [{level}] {message}\n"


def log_warning(message: str) -> None:
    _append(_line("WARN", message))


def log_exception(context: str, exc: BaseException) -> None:
    """Same signature as the beta-report function it replaced, so call sites didn't change."""
    details = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    _append(_line("ERROR", f"{context}: {exc}") + details + "\n")
