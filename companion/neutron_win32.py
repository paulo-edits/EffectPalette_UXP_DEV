"""Python bridge to `neutron_win32_helper.c` compiled with Neutron's `winegcc`.

Lets the native Linux FX.palette companion invoke Win32-only Premiere Pro actions
inside the active Neutron Wine prefix (Labels, Label group, Add Tracks..., and
clipboard XML Paste Attributes) without running Python/Qt under Wine.
"""

from __future__ import annotations

import atexit
import os
import subprocess
import sys
import threading
from pathlib import Path

import neutron_env

SOURCE_FILE = Path(__file__).resolve().parent / "neutron_win32_helper.c"
_serve_lock = threading.Lock()
_serve_proc: subprocess.Popen | None = None


def _shutdown_daemon() -> None:
    global _serve_proc
    proc = _serve_proc
    _serve_proc = None
    if proc is None:
        return
    try:
        if proc.stdin is not None and proc.poll() is None:
            proc.stdin.write("quit\n")
            proc.stdin.flush()
        proc.wait(timeout=1.5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


atexit.register(_shutdown_daemon)


def _runtime_bin_dir(prefix: Path | None = None) -> Path | None:
    """Locate `<neutron>/runtimes/neutron-wine-*/bin` matching the active Premiere process or newest install."""
    if neutron_env.IS_WINDOWS:
        return None
    # Prefer the version referenced by the Premiere desktop entry when available.
    xdg_data = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    runtimes_dir = xdg_data / "neutron" / "runtimes"
    if not runtimes_dir.is_dir():
        return None
    apps_dir = xdg_data / "applications"
    if apps_dir.is_dir():
        for desktop in sorted(apps_dir.glob("neutron-premiere-*.desktop")):
            try:
                text = desktop.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for token in text.split():
                if token.startswith("NEUTRON_WINE_VERSION="):
                    ver = token.split("=", 1)[1].strip()
                    candidate = runtimes_dir / f"neutron-wine-{ver}" / "bin"
                    if (candidate / "wine").is_file() and (candidate / "winegcc").is_file():
                        return candidate
    try:
        candidates = sorted(runtimes_dir.glob("neutron-wine-*/bin"), reverse=True)
    except OSError:
        return None
    for candidate in candidates:
        if (candidate / "wine").is_file() and (candidate / "winegcc").is_file():
            return candidate
    return None


def _helper_binary_path() -> Path:
    cache_dir = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "fxpalette"
    return cache_dir / "fxp_win32_helper.exe.so"


def ensure_helper_built() -> tuple[Path, Path] | None:
    """Return `(wine_bin, helper_exe_so)`, compiling lazily when missing or stale."""
    if neutron_env.IS_WINDOWS or not SOURCE_FILE.is_file():
        return None
    runtime_bin = _runtime_bin_dir()
    if runtime_bin is None:
        return None
    wine_bin = runtime_bin / "wine"
    winegcc_bin = runtime_bin / "winegcc"
    helper_bin = _helper_binary_path()
    try:
        needs_build = (not helper_bin.is_file()) or (SOURCE_FILE.stat().st_mtime > helper_bin.stat().st_mtime)
    except OSError:
        needs_build = True
    if needs_build:
        helper_bin.parent.mkdir(parents=True, exist_ok=True)
        out_base = helper_bin.parent / "fxp_win32_helper"
        result = subprocess.run(
            [str(winegcc_bin), "-O2", "-o", str(out_base), str(SOURCE_FILE), "-lole32", "-luser32", "-lgdi32", "-luuid"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if result.returncode != 0 or not helper_bin.is_file():
            return None
    return wine_bin, helper_bin


def _ensure_daemon_locked() -> subprocess.Popen | None:
    global _serve_proc
    if _serve_proc is not None and _serve_proc.poll() is None:
        return _serve_proc
    prefix = neutron_env.find_neutron_prefix()
    built = ensure_helper_built()
    if prefix is None or built is None:
        return None
    wine_bin, helper_bin = built
    env = os.environ.copy()
    env["WINEPREFIX"] = str(prefix)
    env.setdefault("WINEDEBUG", "-all")
    try:
        proc = subprocess.Popen(
            [str(wine_bin), str(helper_bin), "serve"],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        ready = proc.stdout.readline().strip() if proc.stdout else ""
        if ready != "READY":
            proc.kill()
            return None
        _serve_proc = proc
        return proc
    except Exception:
        return None


def warmup_helper() -> None:
    """Pre-build and start the persistent Wine helper in a background thread."""
    if neutron_env.IS_WINDOWS:
        return

    def _run() -> None:
        with _serve_lock:
            _ensure_daemon_locked()

    threading.Thread(target=_run, daemon=True).start()


def _run_helper(args: list[str], *, timeout: float = 10.0) -> subprocess.CompletedProcess | None:
    # Fast path: persistent Wine helper daemon (~5ms vs ~410ms fresh Wine spawn).
    with _serve_lock:
        proc = _ensure_daemon_locked()
        if proc is not None and proc.stdin is not None and proc.stdout is not None:
            try:
                proc.stdin.write("\t".join(args) + "\n")
                proc.stdin.flush()
                lines: list[str] = []
                rc = 1
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        raise BrokenPipeError("helper closed")
                    stripped = line.rstrip("\r\n")
                    if stripped.startswith("RC="):
                        rc = int(stripped[3:])
                        break
                    lines.append(stripped)
                return subprocess.CompletedProcess(args, rc, "\n".join(lines), "")
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                global _serve_proc
                _serve_proc = None

    prefix = neutron_env.find_neutron_prefix()
    built = ensure_helper_built()
    if prefix is None or built is None:
        return None
    wine_bin, helper_bin = built
    env = os.environ.copy()
    env["WINEPREFIX"] = str(prefix)
    env.setdefault("WINEDEBUG", "-all")
    try:
        return subprocess.run(
            [str(wine_bin), str(helper_bin), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except Exception:
        return None


def find_premiere_window() -> dict | None:
    res = _run_helper(["find"], timeout=6.0)
    if res is None or res.returncode != 0:
        return None
    out = (res.stdout or "").strip()
    if not out.startswith("FOUND=1"):
        return None
    info: dict[str, str] = {}
    for key in ("HWND", "PID"):
        marker = f"{key}="
        if marker in out:
            info[key.lower()] = out.split(marker, 1)[1].split()[0]
    if "TITLE=" in out:
        info["title"] = out.split("TITLE=", 1)[1].strip()
    return info


def send_premiere_key(vk: int, *, ctrl: bool = False, alt: bool = False, shift: bool = False) -> bool:
    """Send a Win32 virtual key chord to Premiere Pro inside the active Neutron prefix."""
    res = _run_helper(
        ["key", str(int(vk)), "1" if ctrl else "0", "1" if alt else "0", "1" if shift else "0"],
        timeout=8.0,
    )
    return res is not None and res.returncode == 0


def run_add_tracks_dialog(
    vk: int,
    *,
    ctrl: bool = False,
    alt: bool = False,
    shift: bool = False,
    need_video: bool = True,
    need_audio: bool = False,
) -> bool:
    """Open Premiere's Add Tracks... dialog inside Neutron, fill amounts, and confirm."""
    res = _run_helper(
        [
            "add-tracks",
            str(int(vk)),
            "1" if ctrl else "0",
            "1" if alt else "0",
            "1" if shift else "0",
            "1" if need_video else "0",
            "1" if need_audio else "0",
        ],
        timeout=12.0,
    )
    return res is not None and res.returncode == 0


def paste_attributes_xml(
    xml_bytes: bytes,
    *,
    vk: int = 0x56,
    ctrl: bool = True,
    alt: bool = True,
    shift: bool = False,
    format_name: str = "PProAE/Exchange/TrackItem",
    wait_dialog_ms: int = 2500,
    screenshot_path: Path | None = None,
    auto_enter: bool = False,
) -> dict:
    """Write XML bytes to the Wine clipboard and trigger Premiere's Paste Attributes shortcut."""
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as tmp:
        tmp.write(xml_bytes)
        tmp_path = Path(tmp.name)
    try:
        xml_arg = str(tmp_path)
        shot_arg = str(screenshot_path) if screenshot_path else ""
        args = [
            "clip-xml-paste",
            format_name,
            xml_arg,
            str(int(vk)),
            "1" if ctrl else "0",
            "1" if alt else "0",
            "1" if shift else "0",
            str(int(wait_dialog_ms)),
            shot_arg,
            "1" if auto_enter else "0",
        ]
        res = _run_helper(args, timeout=max(10.0, wait_dialog_ms / 1000.0 + 6.0))
        if res is None:
            return {"ok": False, "reason": "helper_unavailable", "stdout": "", "stderr": ""}
        return {
            "ok": res.returncode == 0,
            "returncode": res.returncode,
            "stdout": (res.stdout or "").strip(),
            "stderr": (res.stderr or "").strip(),
        }
    finally:
        tmp_path.unlink(missing_ok=True)
