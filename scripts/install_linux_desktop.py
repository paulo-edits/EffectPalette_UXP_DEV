#!/usr/bin/env python3
"""Install FX.palette desktop entries on Linux for KDE Plasma Wayland + Neutron.

Creates zero-root `.desktop` entries under `~/.local/share/applications/` so:
  - FX.palette can be launched from your application menu.
  - A native KDE Plasma Wayland global shortcut (default: Ctrl+Space) can invoke
    `--toggle`, waking the running companion instantaneously over its Unix socket
    (since `pynput` cannot reliably capture global hotkeys under pure Wayland).
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPANION_DIR = REPO_ROOT / "companion"
if str(COMPANION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPANION_DIR))

import neutron_env  # noqa: E402


def _desktop_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"' if any(ch in value for ch in " \t\"'\\$`><~|&;*?#()") else escaped


def _build_exec(python_bin: Path, flag: str | None = None) -> str:
    launcher = REPO_ROOT / "scripts" / "fxpalette-linux.sh"
    if launcher.is_file() and os.access(launcher, os.X_OK):
        parts = [str(launcher)]
    else:
        parts = [str(python_bin), str(COMPANION_DIR / "app.py")]
    if flag:
        parts.append(flag)
    return " ".join(_desktop_quote(p) for p in parts)


def _write_desktop_entries(python_bin: Path, shortcut: str) -> tuple[Path, Path]:
    apps_dir = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    icon_path = COMPANION_DIR / "assets" / "fx_palette.png"

    main_desktop = apps_dir / "fxpalette.desktop"
    main_desktop.write_text(
        "\n".join([
            "[Desktop Entry]",
            "Type=Application",
            "Name=FX.palette",
            "Comment=Floating search palette for Adobe Premiere Pro (Neutron)",
            f"Exec={_build_exec(python_bin)}",
            f"Icon={icon_path}",
            "Terminal=false",
            "Categories=AudioVideo;Video;Utility;",
            "StartupNotify=false",
            "Actions=Toggle;Settings;Quit;",
            "",
            "[Desktop Action Toggle]",
            "Name=Toggle FX.palette",
            f"Exec={_build_exec(python_bin, '--toggle')}",
            "",
            "[Desktop Action Settings]",
            "Name=FX.palette Settings",
            f"Exec={_build_exec(python_bin, '--settings')}",
            "",
            "[Desktop Action Quit]",
            "Name=Quit FX.palette",
            f"Exec={_build_exec(python_bin, '--quit')}",
            "",
        ]),
        encoding="utf-8",
    )

    toggle_desktop = apps_dir / "fxpalette-global-toggle.desktop"
    toggle_lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=Toggle FX.palette",
        "Comment=Show or hide FX.palette over Premiere Pro",
        f"Exec={_build_exec(python_bin, '--toggle')}",
        f"Icon={icon_path}",
        "Terminal=false",
        "NoDisplay=true",
        "StartupNotify=false",
    ]
    if shortcut:
        toggle_lines.append(f"X-KDE-Shortcuts={shortcut}")
    toggle_desktop.write_text("\n".join(toggle_lines) + "\n", encoding="utf-8")
    return main_desktop, toggle_desktop


def _shortcut_to_qt_keycode(shortcut: str) -> int | None:
    """Convert simple shortcuts like 'Ctrl+Space' or 'Alt+Shift+P' to Qt combined keycodes."""
    tokens = [part.strip() for part in str(shortcut or "").split("+") if part.strip()]
    if not tokens:
        return None
    mods = 0
    mod_map = {
        "ctrl": 0x04000000,
        "control": 0x04000000,
        "shift": 0x02000000,
        "alt": 0x08000000,
        "meta": 0x10000000,
        "super": 0x10000000,
    }
    for tok in tokens[:-1]:
        flag = mod_map.get(tok.lower())
        if flag is None:
            return None
        mods |= flag
    key_name = tokens[-1].lower()
    if key_name == "space":
        key = 0x20
    elif len(key_name) == 1 and key_name.isascii():
        key = ord(key_name.upper())
    else:
        return None
    return mods | key


def _register_kde_shortcut(toggle_desktop: Path, shortcut: str) -> bool:
    kwrite = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
    if not kwrite or not shortcut:
        return False
    group = toggle_desktop.name
    value = f"{shortcut},none,Toggle FX.palette"
    result = subprocess.run(
        [kwrite, "--file", "kglobalshortcutsrc", "--group", "services", "--group", group, "--key", "_launch", value],
        check=False,
    )
    kbuild = shutil.which("kbuildsycoca6") or shutil.which("kbuildsycoca5")
    if kbuild:
        subprocess.run([kbuild, "--noincremental"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    gdbus = shutil.which("gdbus")
    keycode = _shortcut_to_qt_keycode(shortcut)
    if gdbus and keycode is not None:
        action_id = f"['{group}', '_launch', 'Toggle FX.palette', 'Toggle FX.palette']"
        subprocess.run(
            [gdbus, "call", "--session", "--dest", "org.kde.kglobalaccel", "--object-path", "/kglobalaccel",
             "--method", "org.kde.KGlobalAccel.doRegister", action_id],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )
        subprocess.run(
            [gdbus, "call", "--session", "--dest", "org.kde.kglobalaccel", "--object-path", "/kglobalaccel",
             "--method", "org.kde.KGlobalAccel.setShortcut", action_id, f"[{keycode}]", "0"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )
    return result.returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Install FX.palette Linux desktop integration (KDE Wayland + Neutron).")
    parser.add_argument("--python", dest="python_bin", default=sys.executable, help="Python interpreter with PySide6 installed.")
    parser.add_argument("--shortcut", default="Ctrl+Space", help="KDE global shortcut hint (default: Ctrl+Space).")
    parser.add_argument("--register-kde-shortcut", action="store_true", help="Write the shortcut into kglobalshortcutsrc via kwriteconfig6.")
    args = parser.parse_args()

    # Keep venv symlink path intact (resolve() would follow `.venv/bin/python` to `/usr/bin/python3`).
    python_bin = Path(os.path.abspath(str(Path(args.python_bin).expanduser())))
    main_desktop, toggle_desktop = _write_desktop_entries(python_bin, args.shortcut)

    print(f"[OK] Desktop entry: {main_desktop}")
    print(f"[OK] Toggle entry : {toggle_desktop}")
    if args.register_kde_shortcut:
        if _register_kde_shortcut(toggle_desktop, args.shortcut):
            print(f"[OK] KDE shortcut registered ({args.shortcut}) — log out/in or reload KGlobalAccel if needed.")
        else:
            print("[WARN] kwriteconfig6/kwriteconfig5 not found; bind the shortcut in System Settings > Keyboard > Shortcuts.")

    prefix = neutron_env.find_neutron_prefix()
    print(f"[INFO] Neutron prefix: {prefix or 'not detected (set FX_PALETTE_NEUTRON_PREFIX)'}")
    print(f"[INFO] Settings path : {neutron_env.settings_file_path()}")
    docs = neutron_env.premiere_documents_roots()
    print(f"[INFO] Premiere docs : {', '.join(str(p) for p in docs)}")
    app_ids = neutron_env.premiere_wayland_app_ids()
    print(f"[INFO] Wayland IDs   : {', '.join(app_ids)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
