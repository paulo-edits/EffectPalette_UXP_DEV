"""Native Premiere Pro File > New menu dispatch via Win32 HMENU + WM_COMMAND.

Premiere Pro on Windows exposes its main menu bar as a real Win32 HMENU.
Items under `File > New` (Adjustment Layer, Bars and Tone, Black Video, Color Matte,
Transparent Video, Universal Counting Leader) can be triggered directly via
`PostMessageW(hwnd, WM_COMMAND, menu_id, 0)` without moving the mouse, without
pixel coordinates, and without requiring `.kys` shortcuts.

Localized menu labels are read from Premiere's own `Dictionaries/<locale>/zdictionary_PPRO_*.dat`
files (all 10 official locales) so discovery works regardless of the user's Premiere language.
"""

from __future__ import annotations

import ctypes
import functools
import time
from ctypes import wintypes
from pathlib import Path

import premiere_names

WM_COMMAND = 0x0111
MF_BYPOSITION = 0x0400

# Dictionary keys (from Premiere's zdictionary_PPRO_*.dat) + English fallback names.
GENERIC_MENU_DICTIONARY_KEYS: dict[str, tuple[str, ...]] = {
    "adjustment_layer": (
        "$$$/Premiere/Menu/MainMenu/File/New/AdjustmentLayer...",
    ),
    "bars_and_tone": (
        "$$$/MediaCore/Importers/ImporterBarsAndTone/Name",
    ),
    "black_video": (
        "$$$/MediaCore/Importers/ImporterBlackMatte/Name",
    ),
    "color_matte": (
        "$$$/MediaCore/Importers/ImporterColorMatte/Name",
    ),
    "transparent_video": (
        "$$$/MediaCore/Importers/ImporterTransparentMatte/Name",
    ),
    "universal_counting_leader": (
        "$$$/MediaCore/Importers/ImporterLeader/Name",
    ),
}

GENERIC_MENU_FALLBACK_NAMES: dict[str, tuple[str, ...]] = {
    "adjustment_layer": ("Adjustment Layer", "Camada de ajuste"),
    "bars_and_tone": ("Bars and Tone", "Barras e tom"),
    "black_video": ("Black Video", "Vídeo em preto", "Video em preto"),
    "color_matte": ("Color Matte", "Cor fosca"),
    "transparent_video": ("Transparent Video", "Vídeo transparente", "Video transparente"),
    "universal_counting_leader": ("Universal Counting Leader", "Líder de contagem universal"),
}

PROJECTS_MENU_NAMES = frozenset({
    "projects", "project", "projetos", "projeto",
    "projekte", "projekt", "projets", "projet",
    "progetti", "progetto", "proyectos", "proyecto",
    "プロジェクト", "프로젝트", "项目", "проекты",
})


def clean_menu_item_text(raw: str) -> str:
    """Strip accelerator `&`, tab shortcut suffix, and trailing ellipsis."""
    text = str(raw or "").split("\t", 1)[0]
    text = text.replace("&&", "\0").replace("&", "").replace("\0", "&").strip()
    for suffix in ("...", "…"):
        if text.endswith(suffix):
            text = text[: -len(suffix)].rstrip()
    return text


def _normalize_label(text: str) -> str:
    return " ".join(clean_menu_item_text(text).lower().split())


@functools.lru_cache(maxsize=4)
def all_localized_names_for_generic_items(install_dir: Path | None = None) -> dict[str, frozenset[str]]:
    """Collect normalized localized menu labels for every generic item across all installed Premiere locales."""
    root = install_dir if install_dir is not None else premiere_names.find_install_dir()
    names_by_key: dict[str, set[str]] = {
        key: {_normalize_label(val) for val in vals}
        for key, vals in GENERIC_MENU_FALLBACK_NAMES.items()
    }
    if root is not None:
        dicts_dir = root / "Dictionaries"
        if dicts_dir.is_dir():
            for locale_dir in dicts_dir.iterdir():
                if not locale_dir.is_dir():
                    continue
                dat = locale_dir / f"zdictionary_PPRO_{locale_dir.name}.dat"
                if not dat.is_file():
                    continue
                try:
                    entries = premiere_names.read_dictionary(root, locale_dir.name)
                except Exception:
                    continue
                for generic_key, dict_keys in GENERIC_MENU_DICTIONARY_KEYS.items():
                    for dkey in dict_keys:
                        val = entries.get(dkey)
                        if val:
                            cleaned = _normalize_label(premiere_names.clean_label(val))
                            if cleaned:
                                names_by_key[generic_key].add(cleaned)
    return {key: frozenset(vals) for key, vals in names_by_key.items()}


def _user32():
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    u32.GetMenu.argtypes = [wintypes.HWND]
    u32.GetMenu.restype = wintypes.HMENU
    u32.GetSubMenu.argtypes = [wintypes.HMENU, ctypes.c_int]
    u32.GetSubMenu.restype = wintypes.HMENU
    u32.GetMenuItemCount.argtypes = [wintypes.HMENU]
    u32.GetMenuItemCount.restype = ctypes.c_int
    u32.GetMenuStringW.argtypes = [wintypes.HMENU, ctypes.c_uint, wintypes.LPWSTR, ctypes.c_int, ctypes.c_uint]
    u32.GetMenuStringW.restype = ctypes.c_int
    u32.GetMenuItemID.argtypes = [wintypes.HMENU, ctypes.c_int]
    u32.GetMenuItemID.restype = ctypes.c_uint
    u32.PostMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
    u32.PostMessageW.restype = ctypes.c_bool
    return u32


def _menu_text(u32, hmenu, pos: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    u32.GetMenuStringW(hmenu, pos, buf, 256, MF_BYPOSITION)
    return buf.value


def find_file_new_command_id(
    premiere_hwnd: int,
    generic_key: str,
    *,
    localized_names: dict[str, frozenset[str]] | None = None,
) -> tuple[int | None, str]:
    """Locate the Win32 menu command ID for `generic_key` inside Premiere's `File > New` submenu."""
    if not premiere_hwnd or generic_key not in GENERIC_MENU_FALLBACK_NAMES:
        return None, ""
    names_map = localized_names if localized_names is not None else all_localized_names_for_generic_items()
    candidates = names_map.get(generic_key, frozenset())
    if not candidates:
        return None, ""
    try:
        u32 = _user32()
        hmenu = u32.GetMenu(premiere_hwnd)
        if not hmenu:
            return None, ""
        file_menu = u32.GetSubMenu(hmenu, 0)
        if not file_menu:
            return None, ""
        new_menu = u32.GetSubMenu(file_menu, 0)
        if not new_menu:
            return None, ""
        count = u32.GetMenuItemCount(new_menu)
        for idx in range(max(0, count)):
            raw_text = _menu_text(u32, new_menu, idx)
            norm = _normalize_label(raw_text)
            if norm in candidates:
                cmd_id = int(u32.GetMenuItemID(new_menu, idx))
                if cmd_id > 0 and cmd_id != 0xFFFFFFFF:
                    return cmd_id, clean_menu_item_text(raw_text)
    except Exception:
        return None, ""
    return None, ""


def find_window_projects_command_id(premiere_hwnd: int) -> int | None:
    """Locate the Win32 menu command ID for `Window > Projects > <Active Project>`."""
    if not premiere_hwnd:
        return None
    try:
        u32 = _user32()
        hmenu = u32.GetMenu(premiere_hwnd)
        if not hmenu:
            return None
        top_count = u32.GetMenuItemCount(hmenu)
        # Window menu is typically index 7, but scan from the right if layout differs.
        search_order = [7] + [i for i in range(top_count - 1, -1, -1) if i != 7]
        for top_idx in search_order:
            if not (0 <= top_idx < top_count):
                continue
            win_menu = u32.GetSubMenu(hmenu, top_idx)
            if not win_menu:
                continue
            wc = u32.GetMenuItemCount(win_menu)
            for j in range(max(0, wc)):
                norm = _normalize_label(_menu_text(u32, win_menu, j))
                if norm in PROJECTS_MENU_NAMES:
                    sub = u32.GetSubMenu(win_menu, j)
                    if sub:
                        cmd_id = int(u32.GetMenuItemID(sub, 0))
                    else:
                        cmd_id = int(u32.GetMenuItemID(win_menu, j))
                    if cmd_id > 0 and cmd_id != 0xFFFFFFFF:
                        return cmd_id
    except Exception:
        return None
    return None


def trigger_file_new_generic_item(premiere_hwnd: int, generic_key: str) -> tuple[bool, str]:
    """Focus Project panel if required (Adjustment Layer) and post WM_COMMAND for `File > New > ...`."""
    cmd_id, label = find_file_new_command_id(premiere_hwnd, generic_key)
    if cmd_id is None:
        return False, ""
    u32 = _user32()
    if generic_key == "adjustment_layer":
        proj_id = find_window_projects_command_id(premiere_hwnd)
        if proj_id:
            u32.PostMessageW(premiere_hwnd, WM_COMMAND, proj_id, 0)
            time.sleep(0.18)
    ok = bool(u32.PostMessageW(premiere_hwnd, WM_COMMAND, cmd_id, 0))
    return ok, label
