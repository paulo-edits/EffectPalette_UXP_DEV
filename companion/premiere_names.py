"""Premiere's own display names for its keyboard-shortcut command IDs.

A Premiere keyboard profile (.kys) names commands by ID ("cmd.sequence.snap"). Premiere's menu
scripts (Settings/EveScripts/**/*.eve) pair a menu command's ID with a string key and an English
default -- menu(text:'$$$/Premiere/Menu/MainMenu/Sequence/Snap=&Snap in Timeline',
idName:'cmd.sequence.snap') -- and its dictionaries (Dictionaries/<locale>/zdictionary_PPRO_*.dat)
translate the key. Commands in no menu (panel navigation, multicam cameras) have no such link on
disk, so they get a readable form of their ID instead.
"""

from __future__ import annotations

import functools
import os
import re
from pathlib import Path

import neutron_env

try:
    import winreg
except ImportError:  # not Windows
    winreg = None

MENU_ENTRY = re.compile(r"text:'(\$\$\$/[^'=]+)=([^']*)'\s*,\s*idName:'([^']+)'")
DICTIONARY_LOCALES = {"en": "en_US", "pt": "pt_BR"}
PREMIERE_REGISTRY_KEY = r"SOFTWARE\Adobe\Premiere Pro"


def find_install_dir() -> Path | None:
    """Premiere's install folder: the registry records each version's Settings folder
    (SequencePresetsPath), newest version first; otherwise Program Files."""
    for settings in _registry_settings_paths():
        install = Path(settings).parent.parent  # <install>/Settings/SequencePresets
        if (install / "Settings" / "EveScripts").is_dir():
            return install
    adobe = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Adobe"
    candidates = sorted(adobe.glob("Adobe Premiere Pro*"), reverse=True)
    found = next((path for path in candidates if (path / "Settings" / "EveScripts").is_dir()), None)
    if found is not None:
        return found
    neutron_installs = neutron_env.premiere_install_roots()
    return neutron_installs[0] if neutron_installs else None


def _registry_settings_paths() -> list[str]:
    if winreg is None:
        return []
    paths = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, PREMIERE_REGISTRY_KEY) as root:
            versions = [winreg.EnumKey(root, index) for index in range(winreg.QueryInfoKey(root)[0])]
            for version in sorted(versions, key=_version_key, reverse=True):
                try:
                    with winreg.OpenKey(root, version) as key:
                        paths.append(str(winreg.QueryValueEx(key, "SequencePresetsPath")[0]))
                except OSError:
                    continue
    except OSError:
        return []
    return paths


def _version_key(text: str) -> tuple:
    return tuple(int(part) if part.isdigit() else -1 for part in text.split("."))


def read_menu_labels(install: Path) -> dict[str, tuple[str, str]]:
    """Command ID -> (string key, English default), from every menu script."""
    labels: dict[str, tuple[str, str]] = {}
    for script in sorted((install / "Settings" / "EveScripts").rglob("*.eve")):
        try:
            text = script.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for key, default, command_id in MENU_ENTRY.findall(text):
            labels.setdefault(command_id, (key, default))
    return labels


def read_dictionary(install: Path, locale: str) -> dict[str, str]:
    path = install / "Dictionaries" / locale / f"zdictionary_PPRO_{locale}.dat"
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return {}
    entries = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('"$$$/') and line.endswith('"') and "=" in line:
            key, _, value = line[1:-1].partition("=")
            entries[key] = value
    return entries


def clean_label(text: str) -> str:
    """'&Snap in Timeline' -> 'Snap in Timeline'; drops translator comments and a trailing ellipsis."""
    text = text.split("#{comment}", 1)[0]
    text = text.replace("&&", "\0").replace("&", "").replace("\0", "&").strip()
    for ellipsis in ("...", "…"):
        if text.endswith(ellipsis):
            text = text[: -len(ellipsis)].rstrip()
    return text


def humanize_command_id(command_id: str) -> str:
    """'cmd.multicam.choose.camera.1' -> 'Multicam › Choose Camera 1', for commands in no menu."""
    parts = [part for part in command_id.split(".") if part]
    if parts and parts[0] == "cmd":
        parts = parts[1:]
    if not parts:
        return command_id
    area = parts[0].capitalize()
    rest = " ".join(part.capitalize() for part in parts[1:])
    return f"{area} › {rest}" if rest else area


class PremiereCommandNames:
    """Names for one language; the menu scripts and the dictionary are read on first use."""

    def __init__(self, install: Path | None, language: str):
        self._install = install
        self._locale = DICTIONARY_LOCALES.get(language, "en_US")
        self._menus: dict[str, tuple[str, str]] | None = None
        self._dictionary: dict[str, str] = {}

    def name(self, command_id: str) -> str:
        if self._menus is None:
            self._menus = read_menu_labels(self._install) if self._install else {}
            if self._menus:
                self._dictionary = read_dictionary(self._install, self._locale)
        entry = self._menus.get(command_id)
        if entry is None:
            return humanize_command_id(command_id)
        key, default = entry
        return clean_label(self._dictionary.get(key) or default) or humanize_command_id(command_id)


@functools.lru_cache(maxsize=4)
def command_names(language: str) -> PremiereCommandNames:
    return PremiereCommandNames(find_install_dir(), language)
