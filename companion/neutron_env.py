"""Linux + Neutron (Wine) environment discovery and path translation for FX.palette.

Pure Python, Qt-free, and a no-op on Windows so existing Windows behavior is unchanged.
Allows the native Linux companion to locate Premiere Pro's profile inside a Neutron prefix
(including symlinked `Documents` folders), translate paths into Windows form for the UXP
plugin running inside Premiere, and use XDG paths for companion settings and IPC.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path, PureWindowsPath

IS_WINDOWS = os.name == "nt" or sys.platform == "win32"

_DEFAULT_WAYLAND_APP_IDS = ("neutron-premiere-adobe",)
_APP_ID_ENV_RE = re.compile(r"NEUTRON_WAYLAND_APP_ID=([^\s\"']+)")


def _is_valid_prefix(path: Path) -> bool:
    try:
        return (path / "drive_c" / "users").is_dir()
    except OSError:
        return False


def _candidate_prefixes_from_json(json_path: Path) -> list[Path]:
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    found: list[Path] = []
    if isinstance(data, dict):
        selected = data.get("selected_prefix")
        if isinstance(selected, str) and selected.strip():
            found.append(Path(selected.strip()))
        entries = data.get("prefixes")
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                    found.append(Path(entry["path"].strip()))
                elif isinstance(entry, str) and entry.strip():
                    found.append(Path(entry.strip()))
    elif isinstance(data, list):
        for entry in data:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                found.append(Path(entry["path"].strip()))
            elif isinstance(entry, str) and entry.strip():
                found.append(Path(entry.strip()))
    return found


def find_neutron_prefix(*, home: Path | None = None, env: dict[str, str] | None = None) -> Path | None:
    """Return the active Neutron Wine prefix on Linux, or None if unavailable."""
    if IS_WINDOWS:
        return None
    environ = os.environ if env is None else env
    user_home = Path.home() if home is None else home

    candidates: list[Path] = []
    for var in ("FX_PALETTE_NEUTRON_PREFIX", "NEUTRON_PREFIX"):
        raw = str(environ.get(var, "")).strip()
        if raw:
            candidates.append(Path(raw).expanduser())

    xdg_config = Path(environ.get("XDG_CONFIG_HOME") or (user_home / ".config"))
    xdg_data = Path(environ.get("XDG_DATA_HOME") or (user_home / ".local" / "share"))
    candidates.extend(_candidate_prefixes_from_json(xdg_config / "collider" / "config.json"))
    candidates.extend(_candidate_prefixes_from_json(xdg_data / "neutron" / "prefixes.json"))

    prefixes_dir = user_home / "Neutron-Prefixes"
    if prefixes_dir.is_dir():
        try:
            preferred = prefixes_dir / "Adobe"
            if preferred.is_dir():
                candidates.append(preferred)
            candidates.extend(sorted(p for p in prefixes_dir.iterdir() if p.is_dir()))
        except OSError:
            pass

    seen: set[Path] = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        if resolved in seen:
            continue
        seen.add(resolved)
        if _is_valid_prefix(candidate):
            return candidate
    return None


def find_wine_user_dir(prefix: Path | None = None, *, env: dict[str, str] | None = None) -> Path | None:
    """Return `<prefix>/drive_c/users/<user>` preferring the current OS username."""
    active = prefix if prefix is not None else find_neutron_prefix(env=env)
    if active is None:
        return None
    users_dir = active / "drive_c" / "users"
    if not users_dir.is_dir():
        return None
    environ = os.environ if env is None else env
    current_user = (environ.get("USER") or environ.get("LOGNAME") or "").strip()
    if current_user:
        preferred = users_dir / current_user
        if preferred.is_dir():
            return preferred
    skip = {"public", "default", "default user", "all users"}
    try:
        for entry in sorted(users_dir.iterdir()):
            if entry.is_dir() and entry.name.lower() not in skip:
                return entry
    except OSError:
        return None
    return None


def find_wine_documents_dir(prefix: Path | None = None) -> Path | None:
    user_dir = find_wine_user_dir(prefix)
    if user_dir is None:
        return None
    docs = user_dir / "Documents"
    try:
        return docs if docs.exists() else None
    except OSError:
        return None


def find_wine_appdata_roaming(prefix: Path | None = None) -> Path | None:
    user_dir = find_wine_user_dir(prefix)
    if user_dir is None:
        return None
    roaming = user_dir / "AppData" / "Roaming"
    try:
        return roaming if roaming.is_dir() else None
    except OSError:
        return None


def premiere_documents_roots(*, home: Path | None = None, env: dict[str, str] | None = None) -> list[Path]:
    """Return candidate `Documents/Adobe/Premiere Pro` roots, newest/active host first."""
    environ = os.environ if env is None else env
    user_home = Path.home() if home is None else home

    if IS_WINDOWS:
        docs = Path(environ.get("USERPROFILE", str(user_home))) / "Documents"
        return [docs / "Adobe" / "Premiere Pro"]

    roots: list[Path] = []
    seen_resolved: set[Path] = set()

    def _add(path: Path | None) -> None:
        if path is None:
            return
        try:
            key = path.resolve()
        except OSError:
            key = path
        if key in seen_resolved:
            return
        seen_resolved.add(key)
        roots.append(path)

    explicit_profile = str(environ.get("USERPROFILE", "")).strip()
    if explicit_profile:
        _add(Path(explicit_profile) / "Documents" / "Adobe" / "Premiere Pro")

    prefix = find_neutron_prefix(home=user_home, env=environ)
    if prefix is not None:
        user_dir = find_wine_user_dir(prefix, env=environ)
        if user_dir is not None:
            _add(user_dir / "Documents" / "Adobe" / "Premiere Pro")

    _add(user_home / "Documents" / "Adobe" / "Premiere Pro")
    _add(user_home / "Documentos" / "Adobe" / "Premiere Pro")
    return roots


def premiere_install_roots(*, prefix: Path | None = None, env: dict[str, str] | None = None) -> list[Path]:
    """Return Premiere Pro install directories inside the Neutron prefix (newest first)."""
    if IS_WINDOWS:
        return []
    active = prefix if prefix is not None else find_neutron_prefix(env=env)
    if active is None:
        return []
    adobe = active / "drive_c" / "Program Files" / "Adobe"
    if not adobe.is_dir():
        return []
    try:
        candidates = sorted(adobe.glob("Adobe Premiere Pro*"), reverse=True)
    except OSError:
        return []
    return [p for p in candidates if (p / "Settings" / "EveScripts").is_dir()]


def _relative_to_dir(target: Path, base: Path) -> Path | None:
    try:
        return target.relative_to(base)
    except ValueError:
        return None


def linux_to_wine_path(path: Path | str, *, prefix: Path | None = None, env: dict[str, str] | None = None) -> str:
    """Translate a Linux path into a Windows path visible inside the Neutron Wine prefix.

    Handles both paths directly inside `<prefix>/drive_c/...` and paths living behind a Wine
    user-folder symlink (e.g. `drive_c/users/paulo/Documents -> /home/paulo/Documentos`).
    Falls back to `Z:\\...` for arbitrary Linux paths.
    """
    raw = str(path)
    if IS_WINDOWS or re.match(r"^[A-Za-z]:[\\/]", raw):
        return raw

    candidate = Path(raw)
    active = prefix if prefix is not None else find_neutron_prefix(env=env)
    if active is not None:
        drive_c = active / "drive_c"
        try:
            resolved_target = candidate.resolve()
        except OSError:
            resolved_target = candidate

        # 1. Check direct containment inside `<prefix>/drive_c` (both lexical and resolved).
        for target_variant in (candidate, resolved_target):
            for base_variant in (drive_c, drive_c.resolve() if drive_c.exists() else drive_c):
                rel = _relative_to_dir(target_variant, base_variant)
                if rel is not None:
                    return str(PureWindowsPath("C:\\", *rel.parts))

        # 2. Check common symlinked user folders (`drive_c/users/<user>/Documents`, etc.).
        user_dir = find_wine_user_dir(active, env=env)
        if user_dir is not None:
            for folder_name in ("Documents", "Desktop", "Downloads", "Videos", "Music", "Pictures"):
                wine_folder = user_dir / folder_name
                if not wine_folder.exists():
                    continue
                try:
                    real_folder = wine_folder.resolve()
                except OSError:
                    continue
                rel = _relative_to_dir(resolved_target, real_folder)
                if rel is not None:
                    return str(PureWindowsPath("C:\\", "users", user_dir.name, folder_name, *rel.parts))

        # 3. Check `dosdevices/z:` style mapping (default Wine root mapping).
        return str(PureWindowsPath("Z:\\", *resolved_target.parts[1:])) if resolved_target.is_absolute() else raw

    return str(PureWindowsPath("Z:\\", *candidate.parts[1:])) if candidate.is_absolute() else raw


def wine_to_linux_path(wine_path: str, *, prefix: Path | None = None, env: dict[str, str] | None = None) -> Path | None:
    """Translate a Windows path (`C:\\...` or `Z:\\...`) back to a Linux Path when possible."""
    raw = str(wine_path or "").strip()
    if not raw:
        return None
    if IS_WINDOWS:
        return Path(raw)
    match = re.match(r"^([A-Za-z]):[\\/](.*)$", raw)
    if not match:
        return Path(raw)
    drive = match.group(1).lower()
    rest = [part for part in re.split(r"[\\/]+", match.group(2)) if part]
    if drive == "z":
        return Path("/", *rest)
    active = prefix if prefix is not None else find_neutron_prefix(env=env)
    if active is None:
        return None
    if drive == "c":
        return active / "drive_c" / Path(*rest)
    dos_drive = active / "dosdevices" / f"{drive}:"
    if dos_drive.exists():
        return dos_drive / Path(*rest)
    return None


def settings_file_path(*, home: Path | None = None, env: dict[str, str] | None = None) -> Path:
    """Return the companion settings.json path.

    Windows keeps the legacy CEP path so existing users retain their settings.
    Linux uses XDG (`~/.config/FX.palette/settings.json`).
    """
    environ = os.environ if env is None else env
    user_home = Path.home() if home is None else home
    if IS_WINDOWS:
        appdata = Path(environ.get("APPDATA", ""))
        return appdata / "Adobe" / "CEP" / "extensions" / "EffectPalette" / "settings.json"
    xdg_config = Path(environ.get("XDG_CONFIG_HOME") or (user_home / ".config"))
    return xdg_config / "FX.palette" / "settings.json"


def control_socket_path(*, env: dict[str, str] | None = None) -> str:
    """Return the Unix domain socket name/path used for single-instance IPC on Linux."""
    environ = os.environ if env is None else env
    runtime_dir = str(environ.get("XDG_RUNTIME_DIR", "")).strip() or "/tmp"
    uid = os.getuid() if hasattr(os, "getuid") else 0
    return str(Path(runtime_dir) / f"fxpalette-{uid}.sock")


def premiere_wayland_app_ids(*, home: Path | None = None, env: dict[str, str] | None = None) -> tuple[str, ...]:
    """Return Wayland app IDs / StartupWMClass values from Neutron Premiere `.desktop` files."""
    if IS_WINDOWS:
        return ()
    environ = os.environ if env is None else env
    user_home = Path.home() if home is None else home
    apps_dir = Path(environ.get("XDG_DATA_HOME") or (user_home / ".local" / "share")) / "applications"
    app_ids: list[str] = []
    if apps_dir.is_dir():
        try:
            for desktop_file in sorted(apps_dir.glob("neutron-premiere-*.desktop")):
                try:
                    content = desktop_file.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for line in content.splitlines():
                    if line.startswith("StartupWMClass="):
                        val = line.split("=", 1)[1].strip()
                        if val and val not in app_ids:
                            app_ids.append(val)
                    elif line.startswith("Exec="):
                        match = _APP_ID_ENV_RE.search(line)
                        if match and match.group(1) not in app_ids:
                            app_ids.append(match.group(1))
        except OSError:
            pass
    return tuple(app_ids) if app_ids else _DEFAULT_WAYLAND_APP_IDS
