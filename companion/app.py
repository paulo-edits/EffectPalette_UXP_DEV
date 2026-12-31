"""
Premiere Pro FX.palette
Atalho: Ctrl+Espaco - abre a paleta de efeitos
"""

import copy
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

try:
    import winreg
except ImportError:
    winreg = None

import app_log
import combos
import frecency
import neutron_env
import neutron_win32
import settings_io
from models import MatchInfo, ResultRowModel, SearchResultSet
from palette_view_models import ApplyController, PaletteViewModel
import premiere_kys
import premiere_menu
from premiere_kys import LABEL_COLOR_COUNT, PremiereCommandShortcut, REQUIRED_PREMIERE_COMMANDS
from qml_host import QmlPaletteHost
from window_control import PaletteWindowController, QuickWindowAdapter, ShadowMarginPassThrough
import premiere_names
import shortcut_keys
from settings_view_models import (AliasesViewModel, CombosViewModel, DiagnosticsViewModel,
                                  GeneralSettingsViewModel, ShortcutsViewModel)
from shortcut_keys import install_shortcut_capture
from window_chrome import ChromeMetrics, WindowChrome

try:
    from native_preset_apply import NativePresetApplicator, warmup_preset_cache
except Exception:
    NativePresetApplicator = None
    warmup_preset_cache = None

try:
    from pynput import keyboard
    HAS_PYNPUT = True
except Exception:
    keyboard = None
    HAS_PYNPUT = False

try:
    from rapidfuzz import fuzz as _rf_fuzz
    HAS_RAPIDFUZZ = True
except ImportError:
    _rf_fuzz = None
    HAS_RAPIDFUZZ = False

FUZZY_THRESHOLD = 65

try:
    from watchdog.events import FileSystemEventHandler
    from watchdog.observers import Observer
    HAS_WATCHDOG = True
except ImportError:
    FileSystemEventHandler = object
    Observer = None
    HAS_WATCHDOG = False

try:
    import pygetwindow as gw
    HAS_PYGETWINDOW = True
except (ImportError, NotImplementedError, Exception):
    gw = None
    HAS_PYGETWINDOW = False
    if os.name == "nt":
        print("[Aviso] pygetwindow indisponivel neste sistema - usando foco nativo quando disponivel")

try:
    from PIL import Image, ImageDraw
    HAS_PIL = True
except ImportError:
    Image = ImageDraw = None
    HAS_PIL = False

try:
    import pystray
    HAS_TRAY = HAS_PIL
except Exception:
    pystray = None
    HAS_TRAY = False

try:
    from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets
    HAS_QT = True
except Exception:
    QtCore = None
    QtGui = None
    QtNetwork = None
    QtWidgets = None
    HAS_QT = False

try:
    from uxp_execution_adapter import (
        PremiereUxpExecutionAdapter,
        UXP_TRANSITIONS_FILE,
        UXP_FAVORITES_FILE,
        UXP_EFFECTS_FILE,
        UXP_PROJECT_ITEMS_FILE,
        UXP_PRESETS_FILE,
        UXP_CUSTOM_FAVORITES_FILE,
        RECONSTRUCT_EASING_DEFAULT,
        TRANSPORT_PORT,
        find_all_prfpset_dirs,
        timeout_seconds_for_effect,
    )
    HAS_UXP_ADAPTER = HAS_QT
except Exception as _uxp_import_error:
    app_log.log_exception("Failed to import uxp_execution_adapter", _uxp_import_error)
    print(f"[Aviso] Falha ao importar uxp_execution_adapter: {_uxp_import_error}")
    PremiereUxpExecutionAdapter = None
    _data_override = os.environ.get("FX_PALETTE_DATA_DIR", "").strip()
    if _data_override:
        _fallback_data_dir = Path(_data_override)
    elif getattr(sys, "frozen", False):
        _fallback_data_dir = Path(sys.executable).resolve().parent / "data"
    else:
        _fallback_data_dir = Path(__file__).resolve().parent / "data"
    UXP_TRANSITIONS_FILE = _fallback_data_dir / "uxp_video_transitions.json"
    UXP_FAVORITES_FILE = _fallback_data_dir / "uxp_favorites.json"
    UXP_EFFECTS_FILE = _fallback_data_dir / "uxp_effects.json"
    RECONSTRUCT_EASING_DEFAULT = True
    TRANSPORT_PORT = 58756

    def find_all_prfpset_dirs() -> list[Path]:
        return []

    def timeout_seconds_for_effect(effect: dict) -> float:
        # Mirrors uxp_execution_adapter's table; only reached if that module failed to import,
        # in which case every action already fails closed through _UnavailableExecutionAdapter.
        return {
            "generic_item": 45.0, "preset": 30.0, "favorite_item": 30.0,
            "timeline_action": 20.0, "project_item": 10.0,
        }.get((effect or {}).get("type"), 5.0)

    UXP_PROJECT_ITEMS_FILE = _fallback_data_dir / "uxp_project_items.json"
    UXP_PRESETS_FILE = _fallback_data_dir / "uxp_presets.json"
    UXP_CUSTOM_FAVORITES_FILE = _fallback_data_dir / "custom_favorites.json"
    HAS_UXP_ADAPTER = False


APPDATA = Path(os.environ.get("APPDATA", ""))

def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = get_app_dir()
ASSETS_DIR = BASE_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"

# Every catalog the palette lists is written here by PremiereUxpExecutionAdapter from the plugin's
# own responses (uxp_*.json). The CEP worker's premiere_*.json exports are no longer read.
DATA_DIR = UXP_EFFECTS_FILE.parent
GOOGLE_SANS_FLEX_REGULAR = FONTS_DIR / "GoogleSansFlex-Regular.ttf"
GOOGLE_SANS_FLEX_MEDIUM = FONTS_DIR / "GoogleSansFlex-Medium.ttf"
CAL_SANS_REGULAR = FONTS_DIR / "CalSans-Regular.ttf"
# One mark for the taskbar, Alt-Tab, every window and the tray (Qt and pystray; the .ico is used
# by the installer and PyInstaller spec).
APP_ICON_PNG = ASSETS_DIR / "fx_palette.png"

# ─── Language / i18n ──────────────────────────────────────────────────────────

SETTINGS_FILE = neutron_env.settings_file_path()
SUPPORTED_LANGUAGES = ("en", "pt")
DEFAULT_NEST_BIN = "Nested Clips"
DEFAULT_NEST_PREFIX = "FXN-"
DEFAULT_PALETTE_SHORTCUT = "Ctrl+Space"
DEFAULT_QUIT_SHORTCUT = ""
PRFSET_RELOAD_COALESCE_MS = 1200
DEFAULT_APP_PREFERENCES = {
    "animations": True,
    "reconstructEasing": True,
    "nativePresetApply": True,
}


_settings_cache: tuple[Path, int | None, int | None, dict] | None = None


def _load_settings_data() -> dict:
    global _settings_cache
    try:
        stat = SETTINGS_FILE.stat()
        key = (SETTINGS_FILE, stat.st_mtime_ns, stat.st_size)
    except OSError:
        key = (SETTINGS_FILE, None, None)
    if _settings_cache is not None and _settings_cache[:3] == key:
        return copy.deepcopy(_settings_cache[3])
    if key[1] is None:
        _settings_cache = (*key, {})
        return {}
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as file_obj:
            data = json.load(file_obj)
        parsed = data if isinstance(data, dict) else {}
    except Exception:
        parsed = {}
    _settings_cache = (*key, copy.deepcopy(parsed))
    return parsed


def _save_settings_data(data: dict) -> None:
    global _settings_cache
    _settings_cache = None
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_safe(SETTINGS_FILE, json.dumps(data, indent=2, ensure_ascii=False))
    except Exception:
        pass


def _load_language() -> str:
    lang = _load_settings_data().get("language", "en")
    return lang if lang in SUPPORTED_LANGUAGES else "en"


def _save_language(lang: str) -> None:
    data = _load_settings_data()
    data["language"] = lang
    _save_settings_data(data)


def load_app_preferences() -> dict:
    raw = _load_settings_data().get("app", {})
    if not isinstance(raw, dict):
        raw = {}
    return {
        "animations": raw.get("animations", DEFAULT_APP_PREFERENCES["animations"]) is not False,
        "reconstructEasing": raw.get("reconstructEasing", DEFAULT_APP_PREFERENCES["reconstructEasing"]) is not False,
        "nativePresetApply": raw.get("nativePresetApply", DEFAULT_APP_PREFERENCES["nativePresetApply"]) is not False,
    }


def save_app_preferences(
    *,
    animations: bool,
    reconstruct_easing: bool,
    native_preset_apply: bool | None = None,
) -> None:
    data = _load_settings_data()
    raw = data.get("app", {})
    if not isinstance(raw, dict):
        raw = {}
    raw["animations"] = bool(animations)
    raw["reconstructEasing"] = bool(reconstruct_easing)
    if native_preset_apply is not None:
        raw["nativePresetApply"] = bool(native_preset_apply)
    data["app"] = raw
    _save_settings_data(data)


def load_ui_density() -> str:
    raw = _load_settings_data().get("app", {})
    if not isinstance(raw, dict):
        return DEFAULT_UI_DENSITY
    value = str(raw.get("uiDensity") or DEFAULT_UI_DENSITY).strip().lower()
    return value if value in UI_DENSITY_PRESETS else DEFAULT_UI_DENSITY


def save_ui_density(density: str) -> str:
    clean = str(density or DEFAULT_UI_DENSITY).strip().lower()
    if clean not in UI_DENSITY_PRESETS:
        clean = DEFAULT_UI_DENSITY
    data = _load_settings_data()
    raw = data.get("app", {})
    if not isinstance(raw, dict):
        raw = {}
    raw["uiDensity"] = clean
    data["app"] = raw
    _save_settings_data(data)
    return clean


def load_core_shortcuts() -> dict[str, str]:
    raw = _load_settings_data().get("app", {})
    if not isinstance(raw, dict):
        raw = {}
    palette_sc = str(raw.get("paletteShortcut") or "").strip()
    if not palette_sc or parse_hotkey_shortcut(palette_sc) is None:
        palette_sc = DEFAULT_PALETTE_SHORTCUT
    if "quitShortcut" in raw:
        quit_raw = "" if raw.get("quitShortcut") is None else str(raw.get("quitShortcut")).strip()
        if quit_raw == "":
            quit_sc = ""
        elif parse_hotkey_shortcut(quit_raw) is not None:
            quit_sc = quit_raw
        else:
            quit_sc = DEFAULT_QUIT_SHORTCUT
    else:
        quit_sc = DEFAULT_QUIT_SHORTCUT
    return {"paletteShortcut": palette_sc, "quitShortcut": quit_sc}


def save_core_shortcuts(*, palette_shortcut: str, quit_shortcut: str) -> None:
    data = _load_settings_data()
    raw = data.get("app", {})
    if not isinstance(raw, dict):
        raw = {}
    palette_clean = str(palette_shortcut or "").strip()
    raw["paletteShortcut"] = palette_clean if palette_clean and parse_hotkey_shortcut(palette_clean) else DEFAULT_PALETTE_SHORTCUT
    quit_clean = "" if quit_shortcut is None else str(quit_shortcut).strip()
    if quit_clean == "":
        raw["quitShortcut"] = ""
    elif parse_hotkey_shortcut(quit_clean) is not None:
        raw["quitShortcut"] = quit_clean
    else:
        raw["quitShortcut"] = DEFAULT_QUIT_SHORTCUT
    data["app"] = raw
    _save_settings_data(data)


def load_usage_stats() -> dict[str, dict]:
    return frecency.sanitize_usage_map(_load_settings_data().get("usage", {}))


def record_item_usage(effect: dict | None, *, now_ts: float | None = None) -> None:
    if not effect or not frecency.item_key(effect):
        return
    data = _load_settings_data()
    data["usage"] = frecency.record_usage_in_dict(data.get("usage"), effect, now_ts=now_ts)
    _save_settings_data(data)


def load_pinned_items() -> list[str]:
    return frecency.sanitize_pins_list(_load_settings_data().get("pins", []))


def toggle_pinned_item(effect: dict | None) -> bool:
    if not effect or not frecency.item_key(effect):
        return False
    data = _load_settings_data()
    updated, is_pinned = frecency.toggle_pin_in_list(data.get("pins"), effect)
    data["pins"] = updated
    _save_settings_data(data)
    return is_pinned


def load_nest_preferences() -> dict[str, str]:
    raw = _load_settings_data().get("app", {})
    if not isinstance(raw, dict):
        raw = {}
    nest_bin = str(raw.get("nestBin") or DEFAULT_NEST_BIN).strip() or DEFAULT_NEST_BIN
    nest_prefix = str(raw.get("nestPrefix") or DEFAULT_NEST_PREFIX).strip() or DEFAULT_NEST_PREFIX
    return {"nestBin": nest_bin, "nestPrefix": nest_prefix}


def save_nest_preferences(*, nest_bin: str, nest_prefix: str) -> None:
    data = _load_settings_data()
    raw = data.get("app", {})
    if not isinstance(raw, dict):
        raw = {}
    raw["nestBin"] = str(nest_bin or DEFAULT_NEST_BIN).strip() or DEFAULT_NEST_BIN
    raw["nestPrefix"] = str(nest_prefix or DEFAULT_NEST_PREFIX).strip() or DEFAULT_NEST_PREFIX
    data["app"] = raw
    _save_settings_data(data)


def load_combo_entries() -> list[dict]:
    return combos.sanitize_combo_entries(_load_settings_data().get("combos", []))


def save_combo_entries(entries: list[dict]) -> None:
    data = _load_settings_data()
    data["combos"] = combos.sanitize_combo_entries(entries)
    _save_settings_data(data)


def load_alias_entries() -> list[dict[str, str]]:
    raw_entries = _load_settings_data().get("aliases", [])
    if not isinstance(raw_entries, list):
        return []
    entries = []
    for entry in raw_entries:
        if not isinstance(entry, dict):
            continue
        alias = str(entry.get("alias", "")).strip()
        target = str(entry.get("target", "")).strip()
        if alias and target:
            entries.append({"alias": alias, "target": target})
    return entries


def validate_alias_entries(entries: list[dict]) -> list[str]:
    errors: list[str] = []
    aliases: dict[str, tuple[int, str]] = {}
    for row, entry in enumerate(entries, 1):
        alias = str(entry.get("alias", "")).strip()
        target = str(entry.get("target", "")).strip()
        if not alias and not target:
            continue
        if not alias or not target:
            errors.append(f"Row {row}: alias and target are required")
            continue
        normalized = normalize_search_text(alias)
        if normalized in aliases:
            errors.append(f"Rows {aliases[normalized][0]} and {row}: duplicate alias")
            continue
        aliases[normalized] = (row, target)

    for normalized, (row, _target) in aliases.items():
        visited = {normalized}
        current = normalized
        while current in aliases:
            next_target = normalize_search_text(aliases[current][1])
            if next_target in visited:
                errors.append(f"Row {row}: alias cycle detected")
                break
            visited.add(next_target)
            current = next_target
    return errors


def save_alias_entries(entries: list[dict]) -> None:
    cleaned = [
        {"alias": str(entry.get("alias", "")).strip(), "target": str(entry.get("target", "")).strip()}
        for entry in entries
        if str(entry.get("alias", "")).strip() or str(entry.get("target", "")).strip()
    ]
    errors = validate_alias_entries(cleaned)
    if errors:
        raise ValueError("; ".join(errors))
    data = _load_settings_data()
    data["aliases"] = cleaned
    _save_settings_data(data)


def resolve_alias_query(query: str, entries: list[dict] | None = None) -> str:
    """Resolve an exact alias, including safe alias chains, to its canonical query."""
    aliases = {
        normalize_search_text(entry.get("alias", "")): str(entry.get("target", "")).strip()
        for entry in (entries if entries is not None else load_alias_entries())
        if normalize_search_text(entry.get("alias", "")) and str(entry.get("target", "")).strip()
    }
    resolved = query.strip()
    visited: set[str] = set()
    while True:
        normalized = normalize_search_text(resolved)
        if normalized in visited or normalized not in aliases:
            return resolved
        visited.add(normalized)
        resolved = aliases[normalized]


def _linux_autostart_file() -> Path:
    xdg_config = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return xdg_config / "autostart" / "fxpalette.desktop"


def startup_registry_enabled() -> bool:
    if not IS_WINDOWS:
        return _linux_autostart_file().is_file()
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            value, _kind = winreg.QueryValueEx(key, "FX.palette")
        return bool(value)
    except OSError:
        return False


def set_startup_registry_enabled(enabled: bool) -> bool:
    if not IS_WINDOWS:
        desktop_file = _linux_autostart_file()
        try:
            if enabled:
                desktop_file.parent.mkdir(parents=True, exist_ok=True)
                python_bin = Path(os.path.abspath(sys.executable))
                app_script = Path(__file__).resolve()
                icon_path = ASSETS_DIR / "fx_palette.png"
                if getattr(sys, "frozen", False):
                    exec_line = f'"{python_bin}"'
                else:
                    import shlex
                    exec_line = " ".join(shlex.quote(p) for p in (str(python_bin), str(app_script)))
                desktop_file.write_text(
                    "\n".join([
                        "[Desktop Entry]",
                        "Type=Application",
                        "Name=FX.palette",
                        "Comment=Floating search palette for Adobe Premiere Pro (Neutron)",
                        f"Exec={exec_line}",
                        f"Icon={icon_path}",
                        "Terminal=false",
                        "StartupNotify=false",
                        "X-GNOME-Autostart-enabled=true",
                        "",
                    ]),
                    encoding="utf-8",
                )
            else:
                desktop_file.unlink(missing_ok=True)
            return True
        except OSError:
            return False
    if winreg is None:
        return False
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            if enabled:
                executable = Path(sys.executable if getattr(sys, "frozen", False) else sys.argv[0]).resolve()
                winreg.SetValueEx(key, "FX.palette", 0, winreg.REG_SZ, f'"{executable}"')
            else:
                try:
                    winreg.DeleteValue(key, "FX.palette")
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


CURRENT_LANGUAGE = _load_language()


def apply_language(lang: str) -> bool:
    """Switch the language in memory. Everything that calls tr() follows from here on;
    the palette re-reads its strings through QtEffectPalette.on_language_changed()."""
    global CURRENT_LANGUAGE
    if lang not in SUPPORTED_LANGUAGES or lang == CURRENT_LANGUAGE:
        return False
    CURRENT_LANGUAGE = lang
    _retranslate_static_items()
    return True


def set_language(lang: str) -> None:
    if apply_language(lang):
        _save_language(lang)


def _retranslate_static_items() -> None:
    """Names built with tr() at import time; they have to follow a later switch."""
    for action in TIMELINE_ACTIONS:
        label_key = action.get("labelKey")
        if label_key:
            action["name"] = tr(label_key)
        elif action.get("action") == "nest":
            action["name"] = tr("timeline_action_nest")


STRINGS: dict[str, dict[str, str]] = {
    # Footer hint
    "search_placeholder": {"en": "Search effects, presets, transitions…", "pt": "Buscar efeitos, presets, transições…"},
    # App window
    "app_window_title": {"en": "Settings", "pt": "Configurações"},
    "section_general": {"en": "General", "pt": "Geral"},
    "section_shortcuts": {"en": "Shortcuts", "pt": "Atalhos"},
    "section_aliases": {"en": "Aliases", "pt": "Aliases"},
    "section_diagnostics": {"en": "Diagnostics", "pt": "Diagnóstico"},
    "section_general_desc": {"en": "How FX.palette looks and behaves. Changes apply immediately.",
                             "pt": "Aparência e comportamento do FX.palette. As mudanças valem na hora."},
    "section_shortcuts_desc": {"en": "Pick an action and press the keys. F13–F24 work well with Stream Deck.",
                               "pt": "Escolha uma ação e pressione as teclas. F13–F24 funcionam bem com o Stream Deck."},
    "section_aliases_desc": {"en": "Short names for effects, presets, labels and actions.",
                             "pt": "Nomes curtos para efeitos, presets, labels e ações."},
    "section_diagnostics_desc": {"en": "Checks that FX.palette can reach Premiere, and fixes for what it can't.",
                                 "pt": "Verifica se o FX.palette alcança o Premiere, e como corrigir o que falhar."},
    "settings_language": {"en": "Language", "pt": "Idioma"},
    "settings_animations": {"en": "Interface animations", "pt": "Animações da interface"},
    "settings_animations_hint": {"en": "Slides, fades and the moving selection",
                                 "pt": "Deslizes, esmaecimentos e a seleção que se move"},
    "settings_ui_density": {"en": "Palette size / density", "pt": "Tamanho / densidade da paleta"},
    "settings_ui_density_hint": {"en": "Switch live between ultra-compact, compact and comfortable",
                                 "pt": "Troca ao vivo entre ultra-compacto, compacto e confortável"},
    "ui_density_ultra": {"en": "Ultra-compact (456px)", "pt": "Ultra-compacto (456px)"},
    "ui_density_compact": {"en": "Compact (520px)", "pt": "Compacto (520px)"},
    "ui_density_comfortable": {"en": "Comfortable (600px)", "pt": "Confortável (600px)"},
    "settings_group_interface": {"en": "Interface", "pt": "Interface"},
    "settings_group_shortcuts": {"en": "Global shortcuts", "pt": "Atalhos globais"},
    "settings_group_favorites": {"en": "Favorites", "pt": "Favoritos"},
    "settings_group_premiere": {"en": "Premiere & Nest", "pt": "Premiere & Nest"},
    "settings_group_backup": {"en": "Backup", "pt": "Backup"},
    "settings_native_preset_apply": {"en": "Apply presets natively (exact curves & plugins)",
                                     "pt": "Aplicar presets nativamente (curvas e plugins exatos)"},
    "settings_native_preset_apply_hint": {"en": "Uses Premiere's Paste Attributes for exact Bezier curves and third-party plugins",
                                          "pt": "Usa o Colar Atributos do Premiere com curvas Bezier exatas e plugins de terceiros"},
    "settings_easing": {"en": "Reconstruct preset easing", "pt": "Recriar o easing dos presets"},
    "settings_easing_hint": {"en": "More faithful keyframe curves, slightly slower",
                             "pt": "Curvas de keyframe mais fiéis, um pouco mais lento"},
    "status_no_selected_clips": {"en": "Select at least one clip in the Timeline",
                                 "pt": "Selecione pelo menos um clipe na Timeline"},
    "settings_startup": {"en": "Start with Windows" if neutron_env.IS_WINDOWS else "Start on login",
                         "pt": "Iniciar com o Windows" if neutron_env.IS_WINDOWS else "Iniciar com o sistema"},
    "settings_startup_failed": {"en": "Windows didn't allow this change." if neutron_env.IS_WINDOWS else "The system didn't allow this change.",
                                "pt": "O Windows não permitiu esta mudança." if neutron_env.IS_WINDOWS else "O sistema não permitiu esta mudança."},
    "settings_palette_shortcut": {"en": "Open the palette", "pt": "Abrir a paleta"},
    "settings_palette_shortcut_hint": {"en": "Global shortcut, works over Premiere",
                                       "pt": "Atalho global, funciona sobre o Premiere"},
    "settings_quit_shortcut": {"en": "Quit FX.palette", "pt": "Encerrar o FX.palette"},
    "settings_quit_shortcut_hint": {"en": "Global shortcut (press Backspace to disable)",
                                    "pt": "Atalho global (pressione Backspace para desativar)"},
    "settings_shortcut_disabled": {"en": "Disabled", "pt": "Desativado"},
    "settings_shortcut_reset": {"en": "Reset to default", "pt": "Restaurar padrão"},
    "settings_shortcut_conflict": {"en": "{shortcut} is already in use.",
                                   "pt": "{shortcut} já está em uso."},
    "settings_favorites_template": {"en": "Premiere favorites template",
                                    "pt": "Projeto de favoritos do Premiere"},
    "settings_favorites_template_hint": {"en": "Drag items into FX.palette_Favorites inside this project",
                                         "pt": "Arraste itens para a pasta FX.palette_Favorites dentro deste projeto"},
    "settings_favorites_open_template": {"en": "Open template", "pt": "Abrir template"},
    "settings_favorites_template_missing": {"en": "Template project not found. Open Premiere with the plugin loaded first.",
                                            "pt": "Projeto template não encontrado. Abra o Premiere com o plugin carregado primeiro."},
    "settings_favorites_summary": {"en": "{count} favorite(s) loaded", "pt": "{count} favorito(s) carregado(s)"},
    "settings_favorites_media": {"en": "Quick media favorites", "pt": "Mídias rápidas nos favoritos"},
    "settings_favorites_media_hint": {"en": "Local files available without opening the template project",
                                      "pt": "Arquivos locais disponíveis sem precisar abrir o projeto template"},
    "settings_favorites_add_media": {"en": "Add media…", "pt": "Adicionar mídia…"},
    "settings_favorites_dialog_title": {"en": "Choose favorite media files", "pt": "Escolher mídias favoritas"},
    "transition_modifiers_hint": {"en": "Enter: Start · Shift: End · Ctrl: Both",
                                  "pt": "Enter: Início · Shift: Fim · Ctrl: Ambos"},
    "transition_pos_end": {"en": "End", "pt": "Fim"},
    "transition_pos_both": {"en": "Both", "pt": "Ambos"},
    "shortcut_action_open_palette": {"en": "Open FX.palette", "pt": "Abrir FX.palette"},
    "shortcut_action_nest": {"en": "Create nested sequence", "pt": "Criar sequência aninhada"},
    "shortcuts_cat_fxpalette": {"en": "FX.palette", "pt": "FX.palette"},
    "shortcuts_cat_labels": {"en": "Labels", "pt": "Labels"},
    "shortcuts_cat_aliases": {"en": "Aliases", "pt": "Aliases"},
    "shortcuts_cat_video": {"en": "Video effects", "pt": "Efeitos de vídeo"},
    "shortcuts_cat_audio": {"en": "Audio effects", "pt": "Efeitos de áudio"},
    "shortcuts_cat_transitions": {"en": "Transitions", "pt": "Transições"},
    "shortcuts_cat_presets": {"en": "Presets", "pt": "Presets"},
    "shortcuts_cat_favorites": {"en": "Favorites", "pt": "Favoritos"},
    "shortcuts_cat_custom": {"en": "Custom", "pt": "Personalizados"},
    "shortcuts_alias_target": {"en": "Target: {target}", "pt": "Alvo: {target}"},
    "shortcuts_search_placeholder": {"en": "Search commands…", "pt": "Pesquisar comandos…"},
    "shortcuts_all_categories": {"en": "All categories", "pt": "Todas as categorias"},
    "shortcuts_assigned_only": {"en": "Assigned only", "pt": "Somente atribuídos"},
    "shortcuts_hint": {"en": "Select a command and press Enter, or click its shortcut. Esc cancels, Backspace clears.",
                       "pt": "Selecione um comando e pressione Enter, ou clique no atalho. Esc cancela, Backspace remove."},
    "shortcuts_press_keys": {"en": "Press keys…", "pt": "Pressione as teclas…"},
    "shortcuts_remove": {"en": "Remove shortcut", "pt": "Remover atalho"},
    "shortcuts_summary": {"en": "{count} commands · {assigned} assigned", "pt": "{count} comandos · {assigned} atribuídos"},
    "shortcuts_invalid": {"en": "That key can't be used in a shortcut.", "pt": "Essa tecla não pode ser usada em um atalho."},
    "shortcuts_reserved": {"en": "{shortcut} is reserved for {owner}.", "pt": "{shortcut} é reservado para {owner}."},
    "shortcuts_reserved_palette": {"en": "opening the palette", "pt": "abrir a paleta"},
    "shortcuts_reserved_quit": {"en": "quitting FX.palette", "pt": "encerrar o FX.palette"},
    "shortcuts_duplicate": {"en": "{shortcut} is already used by “{name}”.", "pt": "{shortcut} já é usado por “{name}”."},
    "shortcuts_premiere_conflict": {"en": "Also a Premiere shortcut: {commands}", "pt": "Também é atalho do Premiere: {commands}"},
    "shortcuts_register_failed": {"en": "Windows didn't accept this shortcut. Another app may be using it." if neutron_env.IS_WINDOWS else "The system didn't accept this shortcut. Another app may be using it.",
                                  "pt": "O Windows não aceitou este atalho. Outro app pode estar usando." if neutron_env.IS_WINDOWS else "O sistema não aceitou este atalho. Outro app pode estar usando."},
    "aliases_add": {"en": "Add alias", "pt": "Adicionar alias"},
    "aliases_hint": {"en": "Type the alias, then pick what it stands for.",
                     "pt": "Digite o alias e escolha o que ele representa."},
    "aliases_alias_placeholder": {"en": "alias", "pt": "alias"},
    "aliases_choose_target": {"en": "Choose a target…", "pt": "Escolha um alvo…"},
    "aliases_remove": {"en": "Remove alias", "pt": "Remover alias"},
    "aliases_empty": {"en": "No aliases yet.", "pt": "Nenhum alias ainda."},
    "aliases_summary": {"en": "{count} aliases", "pt": "{count} aliases"},
    "aliases_required": {"en": "Both the alias and its target are needed.", "pt": "O alias e o alvo são obrigatórios."},
    "aliases_duplicate": {"en": "“{alias}” is already an alias.", "pt": "“{alias}” já é um alias."},
    "aliases_cycle": {"en": "These aliases point at each other.", "pt": "Estes aliases apontam um para o outro."},
    "aliases_target_missing": {"en": "The search finds nothing for “{target}”.", "pt": "A busca não encontra nada para “{target}”."},
    "aliases_target_search": {"en": "Search effects, presets and actions…", "pt": "Pesquisar efeitos, presets e ações…"},
    "aliases_close_picker": {"en": "Close", "pt": "Fechar"},
    "aliases_kind_all": {"en": "All", "pt": "Todos"},
    "aliases_kind_actions": {"en": "FX.palette actions", "pt": "Ações do FX.palette"},
    "aliases_kind_labels": {"en": "Labels", "pt": "Labels"},
    "aliases_kind_video_effects": {"en": "Video effects", "pt": "Efeitos de vídeo"},
    "aliases_kind_audio_effects": {"en": "Audio effects", "pt": "Efeitos de áudio"},
    "aliases_kind_transitions": {"en": "Transitions", "pt": "Transições"},
    "aliases_kind_presets": {"en": "Presets", "pt": "Presets"},
    "aliases_kind_favorites": {"en": "Favorites", "pt": "Favoritos"},
    "aliases_kind_generic_items": {"en": "Generic items", "pt": "Itens genéricos"},
    "diag_ready": {"en": "Ready", "pt": "Pronto"},
    "diag_premiere": {"en": "Premiere Pro", "pt": "Premiere Pro"},
    "diag_premiere_running": {"en": "Running", "pt": "Em execução"},
    "diag_premiere_not_running": {"en": "Not running", "pt": "Não está em execução"},
    "diag_premiere_fix": {"en": "Start Premiere Pro, then refresh.", "pt": "Abra o Premiere Pro e atualize."},
    "diag_catalog": {"en": "Catalog", "pt": "Catálogo"},
    "diag_catalog_details": {"en": "{count} items · {source}", "pt": "{count} itens · {source}"},
    "diag_catalog_issues": {"en": " · {count} issue(s)", "pt": " · {count} problema(s)"},
    "diag_catalog_fix": {"en": "Reload the catalog and check the data folder.", "pt": "Recarregue o catálogo e verifique a pasta de dados."},
    "diag_uxp_transport": {"en": "UXP plugin", "pt": "Plugin UXP"},
    "diag_uxp_connected": {"en": "Connected on port {port}", "pt": "Conectado na porta {port}"},
    "diag_uxp_listening": {"en": "Waiting for the plugin", "pt": "Aguardando o plugin"},
    "diag_uxp_not_started": {"en": "Transport not started", "pt": "Transporte não iniciado"},
    "diag_uxp_transport_fix": {"en": "Load the FX.palette plugin in Premiere (UDT: Load & Watch)." if neutron_env.IS_WINDOWS else "Install/enable the FX.palette plugin in Premiere via Neutron/Collider and restart Premiere.",
                               "pt": "Carregue o plugin FX.palette no Premiere (UDT: Load & Watch)." if neutron_env.IS_WINDOWS else "Instale/ative o plugin FX.palette no Premiere via Neutron/Collider e reinicie o Premiere."},
    "diag_shortcut_profile": {"en": "Premiere shortcut profile", "pt": "Perfil de atalhos do Premiere"},
    "diag_shortcut_profile_fix": {"en": "Open Premiere and save a keyboard shortcut profile.", "pt": "Abra o Premiere e salve um perfil de atalhos."},
    "diag_premiere_bindings": {"en": "Premiere bindings (Nest, Labels, Add Tracks)",
                               "pt": "Atalhos internos do Premiere (Nest, Labels, Add Tracks)"},
    "diag_bindings_details": {"en": "{bound}/{total} commands bound", "pt": "{bound}/{total} comandos vinculados"},
    "diag_premiere_bindings_fix": {"en": "Click \"Configure shortcuts\" to bind them automatically (Premiere must be closed).",
                                   "pt": "Clique em \"Configurar atalhos\" para vincular automaticamente (o Premiere precisa estar fechado)."},
    "diag_action_configure_premiere_bindings": {"en": "Configure shortcuts", "pt": "Configurar atalhos"},
    "diag_bindings_configured": {"en": "Configured {added} shortcut(s) in {profile}. Reopen Premiere to use them.",
                                 "pt": "{added} atalho(s) configurado(s) em {profile}. Reabra o Premiere para usar."},
    "diag_bindings_already_ok": {"en": "All shortcuts are already configured.",
                                 "pt": "Todos os atalhos já estão configurados."},
    "diag_bindings_waiting_close": {"en": "Premiere is open. Close Premiere — shortcuts will be configured automatically.",
                                    "pt": "O Premiere está aberto. Feche o Premiere — os atalhos serão configurados automaticamente."},
    "diag_bindings_no_profile": {"en": "No Premiere keyboard profile found. Open Premiere > Edit > Keyboard Shortcuts, click OK once, then try again.",
                                 "pt": "Nenhum perfil de atalhos encontrado. Abra o Premiere > Editar > Atalhos de Teclado, clique em OK uma vez e tente de novo."},
    "diag_bindings_failed": {"en": "Could not update the keyboard profile: {error}",
                             "pt": "Não foi possível atualizar o perfil de atalhos: {error}"},
    "diag_global_shortcuts": {"en": "Shortcuts", "pt": "Atalhos"},
    "diag_shortcuts_details": {"en": "{count} custom · {refused} refused by Windows" if neutron_env.IS_WINDOWS else "{count} custom · {refused} refused by system",
                               "pt": "{count} personalizados · {refused} recusados pelo Windows" if neutron_env.IS_WINDOWS else "{count} personalizados · {refused} recusados pelo sistema"},
    "diag_global_shortcuts_fix": {"en": "Review the shortcuts marked in red.", "pt": "Revise os atalhos marcados em vermelho."},
    "diag_executor": {"en": "Premiere executor", "pt": "Executor do Premiere"},
    "diag_executor_fix": {"en": "The UXP plugin must be loaded in Premiere for actions to run.", "pt": "O plugin UXP precisa estar carregado no Premiere para executar ações."},
    "diag_preset_catalog": {"en": "Preset catalog", "pt": "Catálogo de presets"},
    "diag_preset_imported": {"en": "Imported", "pt": "Importado"},
    "diag_preset_not_imported": {"en": "Not imported", "pt": "Não importado"},
    "diag_preset_catalog_fix": {"en": "Pick a .prfpset file to enable preset apply.", "pt": "Escolha um arquivo .prfpset para aplicar presets."},
    "diag_action_refresh_catalog": {"en": "Reload catalog", "pt": "Recarregar catálogo"},
    "diag_action_edit_shortcuts": {"en": "Edit shortcuts", "pt": "Editar atalhos"},
    "diag_action_open_shortcut_folder": {"en": "Open folder", "pt": "Abrir pasta"},
    "diag_action_open_data_folder": {"en": "Open data folder", "pt": "Abrir pasta de dados"},
    "diag_action_import_preset_catalog": {"en": "Import .prfpset…", "pt": "Importar .prfpset…"},
    "diag_refresh": {"en": "Refresh", "pt": "Atualizar"},
    "diag_reload_catalogs": {"en": "Reload catalogs from Premiere", "pt": "Recarregar catálogos do Premiere"},
    "diag_reload_requested": {"en": "Asked the plugin to send its catalogs again.", "pt": "Pedi ao plugin que envie os catálogos de novo."},
    "diag_reload_offline": {"en": "The plugin isn't connected; reloaded the local files.", "pt": "O plugin não está conectado; recarreguei os arquivos locais."},
    "diag_import_done": {"en": "Preset catalog imported.", "pt": "Catálogo de presets importado."},
    "diag_import_failed": {"en": "No .prfpset file was imported.", "pt": "Nenhum arquivo .prfpset foi importado."},
    "diag_waiting_file": {"en": "Waiting for the file in Premiere…", "pt": "Aguardando o arquivo no Premiere…"},
    "diag_version": {"en": "FX.palette {version}", "pt": "FX.palette {version}"},
    "diag_log": {"en": "Error log (DEV build)", "pt": "Log de erros (build DEV)"},
    "diag_open_log": {"en": "Open log", "pt": "Abrir log"},
    "diag_summary_ok": {"en": "Everything looks good.", "pt": "Tudo certo."},
    "diag_summary_attention": {"en": "{count} item(s) need attention.", "pt": "{count} item(s) precisam de atenção."},
    # Result-row type badges
    "type_effect": {"en": "Effect", "pt": "Efeito"},
    "type_preset": {"en": "Preset", "pt": "Preset"},
    "type_transition": {"en": "Transition", "pt": "Transição"},
    "type_project": {"en": "Project", "pt": "Projeto"},
    "type_label": {"en": "Label", "pt": "Label"},
    "type_action": {"en": "Action", "pt": "Ação"},
    "type_favorite": {"en": "Favorite", "pt": "Favorito"},
    "type_generic_item": {"en": "New Item", "pt": "Novo Item"},
    # Status / apply flow
    "status_requesting_refresh": {"en": "Requesting update from Premiere...", "pt": "Solicitando atualização ao Premiere..."},
    "status_no_response": {"en": "Premiere did not respond", "pt": "Premiere não respondeu"},
    "status_applied": {"en": "[Applied] {name}", "pt": "[Aplicado] {name}"},
    "status_applied_partial": {"en": "[Applied] {name} — without: {skipped}",
                               "pt": "[Aplicado] {name} — sem: {skipped}"},
    "status_applied_cut": {"en": "[Applied] {name} — animation cut at the end of the clip",
                           "pt": "[Aplicado] {name} — animação cortada no fim do clipe"},
    "status_cut_note": {"en": "animation cut at the end of the clip", "pt": "animação cortada no fim do clipe"},
    "status_send_failed": {"en": "Failed to send command", "pt": "Falha ao enviar comando"},
    "status_creating_track": {"en": "Creating track...", "pt": "Criando track..."},
    "status_apply_cancelled": {"en": "Application cancelled", "pt": "Aplicação cancelada"},
    "status_no_results": {"en": "0 results", "pt": "0 resultados"},
    "status_results_count": {"en": "{visible}/{total} results", "pt": "{visible}/{total} resultados"},
    "status_shortcut_unavailable": {"en": "Nest has no keyboard shortcut in Premiere", "pt": "Nest não possui atalho configurado no Premiere"},
    "status_premiere_window_unavailable": {"en": "Premiere window unavailable", "pt": "Janela do Premiere indisponível"},
    "status_label_shortcut_unavailable": {"en": "Label shortcut not configured — open Settings > Diagnostics to fix in 1 click",
                                          "pt": "Atalho de label não configurado — abra Configurações > Diagnóstico para corrigir"},
    "label_select_group": {"en": "Select current label group", "pt": "Selecionar grupo da label atual"},
    "label_select_group_desc": {"en": "Select every timeline clip with the same label as the selected clip", "pt": "Seleciona todos os clipes da timeline com a mesma label do clipe selecionado"},
    "no_results_helper": {"en": "No results", "pt": "Nenhum resultado"},
    "action_applying": {"en": "Applying", "pt": "Aplicando"},
    "action_applying_preset": {"en": "Applying preset", "pt": "Aplicando preset"},
    "action_applying_transition": {"en": "Applying transition", "pt": "Aplicando transição"},
    "action_inserting": {"en": "Inserting", "pt": "Inserindo"},
    "action_executing": {"en": "Executing", "pt": "Executando"},
    # System tray menu
    "tray_open_palette": {"en": "Open palette", "pt": "Abrir paleta"},
    "tray_toggle_palette": {"en": "Show/Hide palette", "pt": "Mostrar/Ocultar paleta"},
    "tray_edit_hotkeys": {"en": "Edit custom shortcuts", "pt": "Editar atalhos personalizados"},
    "tray_settings": {"en": "Settings", "pt": "Configurações"},
    "tray_language": {"en": "Language", "pt": "Idioma"},
    "tray_language_en": {"en": "English", "pt": "Inglês"},
    # Inline Nest configuration
    "timeline_action_nest": {"en": "Nest clips", "pt": "Aninhar clipes"},
    "nest_dialog_question": {"en": "Create a nested sequence", "pt": "Criar sequência aninhada"},
    "nest_name_label": {"en": "Sequence name (optional)", "pt": "Nome da sequência (opcional)"},
    "nest_name_hint": {"en": "Empty generates FXN-001, FXN-002...", "pt": "Vazio gera FXN-001, FXN-002..."},
    "nest_cancel": {"en": "Cancel", "pt": "Cancelar"},
    "nest_confirm": {"en": "Create Nest", "pt": "Criar Nest"},
    "color_matte_dialog_question": {"en": "Create Color Matte", "pt": "Criar Color Matte"},
    "color_matte_name_label": {"en": "Matte name (optional)", "pt": "Nome do Color Matte (opcional)"},
    "color_matte_name_hint": {"en": "Empty uses Premiere's default name", "pt": "Vazio usa o nome padrão do Premiere"},
    "color_matte_confirm": {"en": "Create", "pt": "Criar"},
    "tray_language_pt": {"en": "Portuguese", "pt": "Português"},
    "tray_quit": {"en": "Quit", "pt": "Sair"},
    # Bridge failure labels
    "bridge_error_no_selection": {"en": "No selection available", "pt": "Nenhuma seleção disponível"},
    "bridge_error_no_sequence": {"en": "No active sequence", "pt": "Nenhuma sequência ativa"},
    "bridge_error_not_found": {"en": "Item not found", "pt": "Item não encontrado"},
    "bridge_error_not_inserted": {"en": "Item not inserted", "pt": "Item não inserido"},
    "bridge_error_template_missing": {"en": "Missing template", "pt": "Template ausente"},
    "bridge_error_create_failed": {"en": "Failed to create item", "pt": "Falha ao criar item"},
    "bridge_error_not_supported": {"en": "Unsupported item", "pt": "Item não suportado"},
    "bridge_error_command_unavailable": {"en": "Premiere command unavailable", "pt": "Comando indisponível no Premiere"},
    "bridge_error_api_unavailable": {"en": "Premiere subsequence API unavailable", "pt": "API de subsequência indisponível no Premiere"},
    "bridge_error_unsafe_overlap": {"en": "Unselected clips overlap the destination track", "pt": "Há clipes não selecionados na faixa de destino"},
    "bridge_error_generic": {"en": "Failed to apply", "pt": "Falha ao aplicar"},
    # Statuses the companion itself produces (never a plugin-side code)
    "apply_error_not_connected": {"en": "The FX.palette plugin is not connected to Premiere",
                                  "pt": "O plugin FX.palette não está conectado ao Premiere"},
    "apply_error_identity_mismatch": {"en": "Premiere applied a different effect than requested; check the clip",
                                      "pt": "O Premiere aplicou um efeito diferente do pedido; verifique o clipe"},
    "apply_error_catalog_not_ready": {"en": "Still loading the effect catalog from Premiere",
                                      "pt": "Ainda carregando o catálogo de efeitos do Premiere"},
    # Slash command hints & idle state (Pins / Top 6)
    "type_command": {"en": "Command", "pt": "Comando"},
    "idle_badge_pinned": {"en": "Pinned", "pt": "Fixado"},
    "idle_badge_frequent": {"en": "Frequent", "pt": "Mais usado"},
    "pin_item_tip": {"en": "Pin to top (Ctrl+P)", "pt": "Fixar no início (Ctrl+P)"},
    "unpin_item_tip": {"en": "Unpin (Ctrl+P)", "pt": "Desafixar (Ctrl+P)"},
    "slash_cmd_video": {"en": "Filter video effects", "pt": "Filtrar efeitos de vídeo"},
    "slash_cmd_audio": {"en": "Filter audio effects", "pt": "Filtrar efeitos de áudio"},
    "slash_cmd_transitions": {"en": "Filter transitions", "pt": "Filtrar transições"},
    "slash_cmd_presets": {"en": "Filter presets", "pt": "Filtrar presets"},
    "slash_cmd_favorites": {"en": "Filter favorites", "pt": "Filtrar favoritos"},
    "slash_cmd_new_items": {"en": "Filter new items (Adjustment Layer, Color Matte...)", "pt": "Filtrar novos itens (Adjustment Layer, Color Matte...)"},
    "slash_cmd_project": {"en": "Filter project items", "pt": "Filtrar itens do projeto"},
    "slash_cmd_labels": {"en": "Apply timeline clip label", "pt": "Aplicar label ao clipe na timeline"},
    "slash_cmd_all": {"en": "Show all categories", "pt": "Mostrar todas as categorias"},
    # Timeline quick actions (Phase B)
    "timeline_action_remove_all": {"en": "Remove all effects", "pt": "Remover todos os efeitos"},
    "timeline_action_remove_video": {"en": "Remove video effects", "pt": "Remover efeitos de vídeo"},
    "timeline_action_remove_audio": {"en": "Remove audio effects", "pt": "Remover efeitos de áudio"},
    "timeline_action_remove_named": {"en": "Remove effect \"{name}\"", "pt": "Remover efeito \"{name}\""},
    "timeline_action_reset_motion": {"en": "Reset Motion", "pt": "Resetar Motion"},
    "timeline_action_reset_opacity": {"en": "Reset Opacity (100%)", "pt": "Resetar Opacidade (100%)"},
    "timeline_action_set_opacity": {"en": "Set Opacity to {value}%", "pt": "Definir Opacidade para {value}%"},
    "timeline_action_set_scale": {"en": "Set Scale to {value}%", "pt": "Definir Escala para {value}%"},
    "timeline_action_set_rotation": {"en": "Set Rotation to {value}°", "pt": "Definir Rotação para {value}°"},
    # Phase C: Nest config, Export/Import, Macros (Combos), .kys Assistant
    "section_combos": {"en": "Macros", "pt": "Macros"},
    "section_combos_desc": {"en": "Chain multiple actions into a single command.",
                            "pt": "Encadeie ações em um único comando."},
    "type_combo": {"en": "Macro", "pt": "Macro"},
    "combos_add": {"en": "New macro", "pt": "Novo macro"},
    "combos_empty": {"en": "No macros yet.",
                     "pt": "Nenhum macro ainda."},
    "combos_default_name": {"en": "New Macro", "pt": "Novo Macro"},
    "combos_add_step": {"en": "Add step", "pt": "Adicionar passo"},
    "combos_picker_title": {"en": "Add step", "pt": "Adicionar passo"},
    "combos_step_count": {"en": "{count} step(s)", "pt": "{count} passo(s)"},
    "settings_nest_bin": {"en": "Nest destination bin", "pt": "Pasta destino do Nest"},
    "settings_nest_bin_hint": {"en": "Project bin where new nests are filed",
                               "pt": "Pasta do projeto onde novos nests são organizados"},
    "settings_nest_prefix": {"en": "Nest codename prefix", "pt": "Prefixo do codinome do Nest"},
    "settings_nest_prefix_hint": {"en": "Used when creating a nest with a blank name (e.g. FXN-001)",
                                  "pt": "Usado ao criar um nest sem nome (ex.: FXN-001)"},
    "settings_backup": {"en": "Settings backup", "pt": "Backup de configurações"},
    "settings_backup_hint": {"en": "Export or import shortcuts, aliases, combos, pins and favorites",
                             "pt": "Exporte ou importe atalhos, aliases, combos, fixados e favoritos"},
    "settings_export": {"en": "Export JSON…", "pt": "Exportar JSON…"},
    "settings_import": {"en": "Import JSON…", "pt": "Importar JSON…"},
    "settings_exported_ok": {"en": "Settings exported to {path}", "pt": "Configurações exportadas para {path}"},
    "settings_imported_ok": {"en": "Settings imported and applied.", "pt": "Configurações importadas e aplicadas."},
    "settings_backup_failed": {"en": "Backup error: {error}", "pt": "Erro no backup: {error}"},
    "kys_assistant_title": {"en": "Premiere .kys assistant",
                            "pt": "Assistente .kys do Premiere"},
    "kys_assistant_summary": {"en": "{bound}/{total} internal commands bound",
                              "pt": "{bound}/{total} comandos internos vinculados"},
    "kys_assistant_no_profile": {"en": "No active .kys profile found",
                                 "pt": "Nenhum perfil .kys ativo encontrado"},
    "kys_assistant_expand": {"en": "Show 19 commands", "pt": "Ver os 19 comandos"},
    "kys_assistant_collapse": {"en": "Hide commands", "pt": "Ocultar comandos"},
    "kys_assistant_configure": {"en": "Configure / Repair", "pt": "Configurar / Reparar"},
    "kys_assistant_restore": {"en": "Restore latest backup", "pt": "Restaurar último backup"},
    "kys_assistant_bound": {"en": "Bound", "pt": "Vinculado"},
    "kys_assistant_missing": {"en": "Missing", "pt": "Ausente"},
    "kys_restore_ok": {"en": "Backup restored. Reopen Premiere to apply.",
                       "pt": "Backup restaurado. Reabra o Premiere para aplicar."},
    "kys_restore_premiere_open": {"en": "Close Premiere before restoring a .kys backup.",
                                  "pt": "Feche o Premiere antes de restaurar um backup .kys."},
    "kys_restore_failed": {"en": "Could not restore backup: {error}",
                           "pt": "Não foi possível restaurar o backup: {error}"},
}


def tr(key: str, **kwargs) -> str:
    entry = STRINGS.get(key)
    if entry is None:
        return key
    text = entry.get(CURRENT_LANGUAGE) or entry.get("en") or key
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text


CATEGORY_DISPLAY_LABELS: dict[str, dict[str, str]] = {
    "Todos": {"en": "All", "pt": "Todos"},
    "Video": {"en": "Video", "pt": "Vídeo"},
    "Audio": {"en": "Audio", "pt": "Áudio"},
    "Transicoes": {"en": "Transitions", "pt": "Transições"},
    "Presets": {"en": "Presets", "pt": "Presets"},
    "Projeto": {"en": "Project", "pt": "Projeto"},
    "Favoritos": {"en": "Favorites", "pt": "Favoritos"},
    "Novo": {"en": "New", "pt": "Novo"},
}


def tr_category(cat: str) -> str:
    entry = CATEGORY_DISPLAY_LABELS.get(cat)
    if not entry:
        return cat
    return entry.get(CURRENT_LANGUAGE) or entry.get("en") or cat

WATCH_INTERVAL = 3.0
APP_VERSION = "0.58.1"  # kept equal to manifest.json by test_app.AppVersionTests
PREMIERE_PROCESS_NAMES = (
    "Adobe Premiere Pro.exe",
)
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
EVENT_SYSTEM_FOREGROUND = 0x0003
WINEVENT_OUTOFCONTEXT = 0x0000
PROCESSENTRY32W_MAX_PATH = 260
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_NOREMOVE = 0x0000
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
MOD_WIN = 0x0008
VK_SPACE = 0x20
VK_Q = 0x51
RESULT_LIMIT = 150
RELOAD_COALESCE_MS = 80
RESULTS_EXPANDED_HEIGHT = 252
OPEN_ANIMATION_MS = 130
CLOSE_ANIMATION_MS = 100
FIXED_SEARCH_WINDOW_WIDTH = 520
DEFAULT_UI_DENSITY = "compact"
UI_DENSITY_PRESETS = {
    "ultra": {
        "windowWidth": 456,
        "resultsHeight": 218,
        "rowHeight": 30,
        "searchHeight": 36,
        "categoryHeight": 24,
    },
    "compact": {
        "windowWidth": FIXED_SEARCH_WINDOW_WIDTH,
        "resultsHeight": RESULTS_EXPANDED_HEIGHT,
        "rowHeight": 34,
        "searchHeight": 40,
        "categoryHeight": 24,
    },
    "comfortable": {
        "windowWidth": 600,
        "resultsHeight": 310,
        "rowHeight": 42,
        "searchHeight": 46,
        "categoryHeight": 30,
    },
}
POINTER_WINDOW_MARGIN = 12
POINTER_VERTICAL_GAP = 18
OPEN_FOCUS_ATTEMPTS = 2
APPLY_STATUS_INITIAL_DELAY_MS = 40
APPLY_STATUS_POLL_MS = 60
# The per-effect deadlines themselves live in uxp_execution_adapter.EFFECT_TIMEOUT_SECONDS, which
# is what actually enforces them: the adapter marks a request error_timeout, and _poll_apply_status
# acts on that terminal status. This UI-side deadline is only the backstop for an adapter that never
# transitions at all (the stubs below, whose poll_status always returns None), so it deliberately
# sits just *past* the adapter's own - a UI deadline at or below it would pre-empt the real status
# the adapter was about to produce, which is exactly the bug that made both per-effect values above
# unreachable for as long as this module kept its own parallel copy of them.
APPLY_STATUS_TIMEOUT_GRACE_MS = 2000
APPLY_SUCCESS_CLOSE_DELAY_MS = 300


def apply_status_timeout_ms(effect: dict) -> float:
    return timeout_seconds_for_effect(effect) * 1000.0 + APPLY_STATUS_TIMEOUT_GRACE_MS

WATCHED_DATA_FILES = {
    UXP_EFFECTS_FILE.name,
    UXP_TRANSITIONS_FILE.name,
    UXP_PRESETS_FILE.name,
    UXP_PROJECT_ITEMS_FILE.name,
    UXP_FAVORITES_FILE.name,
    UXP_CUSTOM_FAVORITES_FILE.name,
}

FALLBACK_EFFECTS = [
    {"name": "Lumetri Color", "category": "Color", "type": "video"},
    {"name": "Gaussian Blur", "category": "Blur", "type": "video"},
    {"name": "Warp Stabilizer", "category": "Distort", "type": "video"},
    {"name": "Ultra Key", "category": "Keying", "type": "video"},
    {"name": "Parametric EQ", "category": "Audio", "type": "audio"},
    {"name": "Multiband Compressor", "category": "Audio", "type": "audio"},
]

GENERIC_ITEMS = [
    {"name": "Adjustment Layer", "category": "Novo", "type": "generic_item", "genericKey": "adjustment_layer"},
    {"name": "Bars and Tone", "category": "Novo", "type": "generic_item", "genericKey": "bars_and_tone"},
    {"name": "Black Video", "category": "Novo", "type": "generic_item", "genericKey": "black_video"},
    {"name": "Color Matte", "category": "Novo", "type": "generic_item", "genericKey": "color_matte"},
    {"name": "Transparent Video", "category": "Novo", "type": "generic_item", "genericKey": "transparent_video"},
    {"name": "Universal Counting Leader", "category": "Novo", "type": "generic_item", "genericKey": "universal_counting_leader"},
]

TIMELINE_ACTIONS = [
    {
        "name": tr("timeline_action_nest"),
        "labelKey": "timeline_action_nest",
        "searchText": "Nest clips Aninhar clipes",
        "category": "Timeline",
        "type": "timeline_action",
        "action": "nest",
    },
    {
        "name": tr("timeline_action_remove_all"),
        "labelKey": "timeline_action_remove_all",
        "searchText": "Remove all effects clear effects Remover todos os efeitos limpar",
        "category": "Timeline",
        "type": "timeline_action",
        "action": "remove_effects",
        "scope": "all",
    },
    {
        "name": tr("timeline_action_remove_video"),
        "labelKey": "timeline_action_remove_video",
        "searchText": "Remove video effects clear video Remover efeitos de video limpar video",
        "category": "Timeline",
        "type": "timeline_action",
        "action": "remove_effects",
        "scope": "video",
    },
    {
        "name": tr("timeline_action_remove_audio"),
        "labelKey": "timeline_action_remove_audio",
        "searchText": "Remove audio effects clear audio Remover efeitos de audio limpar audio",
        "category": "Timeline",
        "type": "timeline_action",
        "action": "remove_effects",
        "scope": "audio",
    },
    {
        "name": tr("timeline_action_reset_motion"),
        "labelKey": "timeline_action_reset_motion",
        "searchText": "Reset Motion Resetar Motion Movimento",
        "category": "Timeline",
        "type": "timeline_action",
        "action": "set_intrinsic_param",
        "param": "reset_motion",
    },
    {
        "name": tr("timeline_action_reset_opacity"),
        "labelKey": "timeline_action_reset_opacity",
        "searchText": "Reset Opacity Resetar Opacidade",
        "category": "Timeline",
        "type": "timeline_action",
        "action": "set_intrinsic_param",
        "param": "reset_opacity",
    },
]

FILTER_PALETTE = {
    "Todos": "#E4E6EC",
    "Video": "#38BDF8",
    "Audio": "#34D399",
    "Presets": "#FBBF24",
    "Projeto": "#60A5FA",
    "Favoritos": "#F472B6",
    "Novo": "#2DD4BF",
    "Transicoes": "#FB923C",
}

ITEM_TYPE_FILTER_KEYS = {
    "video": "Video",
    "audio": "Audio",
    "preset": "Presets",
    "project_item": "Projeto",
    "transition_video": "Transicoes",
    "transition_audio": "Transicoes",
    "generic_item": "Novo",
    "favorite_item": "Favoritos",
    "favorite": "Favoritos",
    "timeline_action": "Todos",
}

IS_WINDOWS = os.name == "nt"
SINGLE_INSTANCE_MUTEX_NAME = "Local\\FX.palette.Application"
ERROR_ALREADY_EXISTS = 183
_single_instance_mutex_handle = None

if IS_WINDOWS:
    try:
        USER32 = ctypes.windll.user32
    except Exception:
        USER32 = None
else:
    USER32 = None
SW_RESTORE = 9


def acquire_single_instance_lock() -> bool:
    """Keep only one FX.palette process alive per Windows user session."""
    global _single_instance_mutex_handle
    if not IS_WINDOWS:
        return True
    if _single_instance_mutex_handle:
        return True
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.CreateMutexW(None, False, SINGLE_INSTANCE_MUTEX_NAME)
        if not handle:
            return True
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        _single_instance_mutex_handle = (kernel32, handle)
        return True
    except Exception as exc:
        app_log.log_exception("Single-instance lock failed", exc)
        return True


def release_single_instance_lock() -> None:
    global _single_instance_mutex_handle
    lock = _single_instance_mutex_handle
    _single_instance_mutex_handle = None
    if not lock:
        return
    kernel32, handle = lock
    try:
        kernel32.CloseHandle(handle)
    except Exception as exc:
        app_log.log_exception("Single-instance lock release failed", exc)


@dataclass(frozen=True)
class DataPaths:
    data_dir: Path = DATA_DIR
    uxp_transitions_file: Path = UXP_TRANSITIONS_FILE
    uxp_favorites_file: Path = UXP_FAVORITES_FILE
    uxp_effects_file: Path = UXP_EFFECTS_FILE
    uxp_project_items_file: Path = UXP_PROJECT_ITEMS_FILE
    uxp_presets_file: Path = UXP_PRESETS_FILE
    custom_favorites_file: Path = UXP_CUSTOM_FAVORITES_FILE


@dataclass(frozen=True)
class HotkeySpec:
    id: int
    name: str
    modifiers: int
    vk: int
    requires_premiere_focus: bool
    callback_name: str
    action: dict | None = None


_ACTIVE_PREMIERE_VERSION: str | None = None


HOTKEY_MODIFIER_NAMES = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
}

HOTKEY_PUNCTUATION_VKS = {
    ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE,
    "/": 0xBF, "`": 0xC0, "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE,
}
HOTKEY_VK_PUNCTUATION = {vk: key for key, vk in HOTKEY_PUNCTUATION_VKS.items()}


def load_custom_favorites(path: Path = UXP_CUSTOM_FAVORITES_FILE) -> list[dict]:
    """Return user-added local media favorite entries stored in custom_favorites.json."""
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    raw_items = data.get("items", []) if isinstance(data, dict) else []
    entries: list[dict] = []
    seen: set[str] = set()
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        media_path = str(entry.get("mediaPath") or "").strip()
        if not media_path:
            continue
        key = os.path.normcase(os.path.normpath(media_path))
        if key in seen:
            continue
        seen.add(key)
        name = str(entry.get("name") or Path(media_path).name).strip() or Path(media_path).name
        entries.append({"name": name, "mediaPath": media_path})
    return entries


def save_custom_favorites(entries: list[dict], path: Path = UXP_CUSTOM_FAVORITES_FILE) -> None:
    """Persist quick local media favorites atomically."""
    cleaned: list[dict] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        media_path = str(entry.get("mediaPath") or "").strip()
        if not media_path:
            continue
        key = os.path.normcase(os.path.normpath(media_path))
        if key in seen:
            continue
        seen.add(key)
        name = str(entry.get("name") or Path(media_path).name).strip() or Path(media_path).name
        cleaned.append({"name": name, "mediaPath": media_path})
    path.parent.mkdir(parents=True, exist_ok=True)
    write_safe(path, json.dumps({"schemaVersion": 1, "items": cleaned}, indent=2, ensure_ascii=False))


def find_template_project_file(palette=None) -> Path | None:
    """Locate the bundled template_project.prproj via the live plugin or bundled assets."""
    if palette is not None:
        adapter = getattr(palette, "execution_adapter", None)
        diag = adapter.diagnostics() if adapter is not None and hasattr(adapter, "diagnostics") else {}
        raw = str(diag.get("template_project_path") or "").strip()
        if raw:
            candidate = Path(raw)
            if candidate.is_file():
                return candidate
    for candidate in (
        BASE_DIR.parent / "assets" / "template_project" / "template_project.prproj",
        BASE_DIR / "assets" / "template_project" / "template_project.prproj",
    ):
        if candidate.is_file():
            return candidate
    return None


def parse_hotkey_shortcut(shortcut: str) -> tuple[int, int] | None:
    parts = [part.strip().lower() for part in str(shortcut or "").split("+") if part.strip()]
    if not parts:
        return None
    modifiers = MOD_NOREPEAT
    key_name = None
    for part in parts:
        if part in HOTKEY_MODIFIER_NAMES:
            modifiers |= HOTKEY_MODIFIER_NAMES[part]
        elif key_name is None:
            key_name = part
        else:
            return None
    if not key_name:
        return None
    if len(key_name) == 1 and key_name.isalnum():
        vk = ord(key_name.upper())
    elif key_name in HOTKEY_PUNCTUATION_VKS:
        vk = HOTKEY_PUNCTUATION_VKS[key_name]
    elif key_name in shortcut_keys.EXTRA_KEY_VKS:
        vk = shortcut_keys.EXTRA_KEY_VKS[key_name]
    elif key_name == "space":
        vk = VK_SPACE
    elif re.fullmatch(r"f(?:[1-9]|1[0-9]|2[0-4])", key_name):
        vk = 0x70 + int(key_name[1:]) - 1
    else:
        return None
    return modifiers, vk


def hotkey_spec_to_pynput(spec: HotkeySpec) -> str | None:
    parts = []
    if spec.modifiers & MOD_CONTROL:
        parts.append("<ctrl>")
    if spec.modifiers & MOD_ALT:
        parts.append("<alt>")
    if spec.modifiers & MOD_SHIFT:
        parts.append("<shift>")
    if spec.modifiers & MOD_WIN:
        parts.append("<cmd>")
    if spec.vk == VK_SPACE:
        parts.append("<space>")
    elif 0x70 <= spec.vk <= 0x87:
        parts.append(f"<f{spec.vk - 0x70 + 1}>")
    elif spec.vk in HOTKEY_VK_PUNCTUATION:
        parts.append(HOTKEY_VK_PUNCTUATION[spec.vk])
    elif 0x30 <= spec.vk <= 0x39 or 0x41 <= spec.vk <= 0x5A:
        parts.append(chr(spec.vk).lower())
    else:
        return None  # numpad / ABNT keys: pynput has no name for them
    return "+".join(parts)


CUSTOM_HOTKEY_START_ID = 100  # custom spec id = this + the entry's position in "hotkeys"


def load_custom_hotkey_specs(start_id: int = CUSTOM_HOTKEY_START_ID) -> list[HotkeySpec]:
    raw_entries = _load_settings_data().get("hotkeys", [])
    if not isinstance(raw_entries, list):
        return []
    specs = []
    for offset, entry in enumerate(raw_entries):
        if not isinstance(entry, dict) or entry.get("enabled", True) is False:
            continue
        parsed = parse_hotkey_shortcut(entry.get("shortcut", ""))
        action = entry.get("action")
        if parsed is None or not isinstance(action, dict):
            continue
        modifiers, vk = parsed
        specs.append(HotkeySpec(
            id=start_id + offset,
            name=str(entry.get("name") or f"custom_{offset + 1}"),
            modifiers=modifiers,
            vk=vk,
            requires_premiere_focus=bool(entry.get("requiresPremiereFocus", True)),
            callback_name="custom_action",
            action=dict(action),
        ))
    return specs


def load_custom_hotkey_entries() -> list[dict]:
    """Return editable copies of the user-defined shortcut entries."""
    raw_entries = _load_settings_data().get("hotkeys", [])
    if not isinstance(raw_entries, list):
        return []
    return [dict(entry) for entry in raw_entries if isinstance(entry, dict)]


def save_custom_hotkey_entries(entries: list[dict]) -> None:
    data = _load_settings_data()
    data["hotkeys"] = entries
    _save_settings_data(data)


def parse_premiere_command_shortcut(kys_file: Path, command_name: str) -> PremiereCommandShortcut | None:
    """Read one Premiere keyboard command from a .kys shortcut file."""
    return premiere_kys.parse_premiere_command_shortcut(kys_file, command_name)


def find_premiere_kys_file(preferred_version: str | None = None) -> Path | None:
    """The user's most recently written Premiere keyboard profile, or None when there is none yet."""
    version = preferred_version if preferred_version is not None else _ACTIVE_PREMIERE_VERSION
    return premiere_kys.find_premiere_kys_file(preferred_version=version)


def find_premiere_command_shortcut(command_name: str) -> tuple[PremiereCommandShortcut | None, Path | None]:
    kys_file = find_premiere_kys_file()
    if kys_file is None:
        return None, None
    return parse_premiere_command_shortcut(kys_file, command_name), kys_file


def load_premiere_shortcut_conflicts() -> dict[tuple[int, int], tuple[str, ...]]:
    """Index shortcuts from the active Premiere .kys profile."""
    kys_file = find_premiere_kys_file()
    if kys_file is None:
        return {}
    return premiere_kys.parse_kys_conflicts(kys_file)


def send_native_shortcut(shortcut: PremiereCommandShortcut) -> bool:
    if not IS_WINDOWS:
        return neutron_win32.send_premiere_key(
            shortcut.vk,
            ctrl=bool(shortcut.ctrl),
            alt=bool(shortcut.alt),
            shift=bool(shortcut.shift),
        )
    if USER32 is None:
        return False

    keyeventf_extendedkey = 0x0001
    keyeventf_keyup = 0x0002
    input_keyboard = 1
    extended_vks = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x6F, 0xA3, 0xA5}

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class INPUTUNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("union",)
        _fields_ = [("type", wintypes.DWORD), ("union", INPUTUNION)]

    def make_key_event(vk: int, *, key_up: bool = False) -> INPUT:
        scan = int(USER32.MapVirtualKeyW(vk, 0)) & 0xFFFF
        flags = keyeventf_keyup if key_up else 0
        if vk in extended_vks:
            flags |= keyeventf_extendedkey
        event = INPUT()
        event.type = input_keyboard
        event.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
        return event

    target_modifiers = []
    if shortcut.ctrl:
        target_modifiers.append(0x11)  # VK_CONTROL
    if shortcut.alt:
        target_modifiers.append(0x12)  # VK_MENU
    if shortcut.shift:
        target_modifiers.append(0x10)  # VK_SHIFT

    sequence: list[INPUT] = []
    # Release any non-target physical modifiers still held (e.g. a user hotkey like Alt+1).
    for mod_vk in (0x11, 0x12, 0x10, 0x5B, 0x5C):
        if mod_vk not in target_modifiers:
            try:
                if USER32.GetAsyncKeyState(mod_vk) & 0x8000:
                    sequence.append(make_key_event(mod_vk, key_up=True))
            except Exception:
                pass
    for vk in target_modifiers:
        sequence.append(make_key_event(vk, key_up=False))
    sequence.append(make_key_event(shortcut.vk, key_up=False))
    sequence.append(make_key_event(shortcut.vk, key_up=True))
    for vk in reversed(target_modifiers):
        sequence.append(make_key_event(vk, key_up=True))

    try:
        events = (INPUT * len(sequence))(*sequence)
        return int(USER32.SendInput(len(sequence), events, ctypes.sizeof(INPUT))) == len(sequence)
    except Exception:
        return False


def native_window_process_id(hwnd: int | None) -> int | None:
    if not IS_WINDOWS or USER32 is None or not hwnd:
        return None
    try:
        process_id = wintypes.DWORD()
        USER32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(process_id))
        return int(process_id.value) if process_id.value else None
    except Exception:
        return None


def native_process_image_name(process_id: int | None) -> str | None:
    """The executable's file name for a process id, or None when Windows won't say."""
    if not IS_WINDOWS or not process_id:
        return None
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                        ctypes.POINTER(wintypes.DWORD)]
        kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(process_id))
        if not handle:
            return None
        try:
            size = wintypes.DWORD(1024)
            buffer = ctypes.create_unicode_buffer(size.value)
            if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return None
            return Path(buffer.value).name
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return None


def is_premiere_process_name(name: str | None) -> bool:
    return bool(name) and name.lower() in {process.lower() for process in PREMIERE_PROCESS_NAMES}


def window_is_premiere(hwnd: int | None) -> bool:
    """Whether a window belongs to Premiere's process -- its floating panels and dialogs too."""
    name = native_process_image_name(native_window_process_id(hwnd))
    if name is not None:
        return is_premiere_process_name(name)
    return premiere_is_focused()


def send_native_unicode_text(text: str) -> bool:
    if not text:
        return True
    if not IS_WINDOWS or USER32 is None:
        return False

    keyeventf_keyup = 0x0002
    keyeventf_unicode = 0x0004
    input_keyboard = 1

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class INPUTUNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("union",)
        _fields_ = [("type", wintypes.DWORD), ("union", INPUTUNION)]

    try:
        utf16 = text.encode("utf-16-le")
        for offset in range(0, len(utf16), 2):
            code_unit = int.from_bytes(utf16[offset:offset + 2], "little")
            events = (INPUT * 2)()
            events[0].type = input_keyboard
            events[0].ki = KEYBDINPUT(0, code_unit, keyeventf_unicode, 0, 0)
            events[1].type = input_keyboard
            events[1].ki = KEYBDINPUT(0, code_unit, keyeventf_unicode | keyeventf_keyup, 0, 0)
            if USER32.SendInput(2, events, ctypes.sizeof(INPUT)) != 2:
                return False
        return True
    except Exception:
        return False


def send_native_keyboard_text(text: str) -> bool:
    """Type text with the active Windows keyboard layout when Unicode input is rejected."""
    if not text:
        return True
    if not IS_WINDOWS or USER32 is None:
        return False
    key_event_up = 0x0002
    modifier_map = ((0x01, 0x10), (0x02, 0x11), (0x04, 0x12))
    try:
        for character in text:
            key_state = int(USER32.VkKeyScanW(character))
            if key_state == -1:
                return False
            vk = key_state & 0xFF
            modifiers = (key_state >> 8) & 0xFF
            pressed = []
            for flag, modifier_vk in modifier_map:
                if modifiers & flag:
                    USER32.keybd_event(modifier_vk, 0, 0, 0)
                    pressed.append(modifier_vk)
            USER32.keybd_event(vk, 0, 0, 0)
            USER32.keybd_event(vk, 0, key_event_up, 0)
            for modifier_vk in reversed(pressed):
                USER32.keybd_event(modifier_vk, 0, key_event_up, 0)
        return True
    except Exception:
        return False


VK_CAPITAL = 0x14


def caps_lock_is_on() -> bool:
    if not IS_WINDOWS or USER32 is None:
        return False
    try:
        return bool(USER32.GetKeyState(VK_CAPITAL) & 1)
    except Exception:
        return False


def toggle_caps_lock() -> None:
    if not IS_WINDOWS or USER32 is None:
        return
    USER32.keybd_event(VK_CAPITAL, 0x3A, 0, 0)
    USER32.keybd_event(VK_CAPITAL, 0x3A, 0x0002, 0)


def _type_into_native_dialog(text: str) -> bool:
    if not send_native_shortcut(PremiereCommandShortcut(vk=0x41, ctrl=True)):  # Ctrl+A
        return False
    if send_native_unicode_text(text):
        return True
    if not send_native_shortcut(PremiereCommandShortcut(vk=0x41, ctrl=True)):
        return False
    return send_native_keyboard_text(text)


def fill_and_confirm_native_nest_dialog(nest_name: str, *, type_name: bool = True) -> bool:
    """Confirm Premiere's "Nested Sequence Name" dialog, typing the name into it only if asked to.

    With the plugin reachable the name is not typed at all: it names the nest and its clips afterwards
    (timeline.organizeNativeNest), with any characters. Typing it was the source of two bugs reproduced
    on the host: with Caps Lock on the letters came out case-inverted, and "~" or "ç" stopped the typing
    and left the dialog open. Typing stays as the fallback for when the plugin cannot be asked; Caps
    Lock is then turned off for the duration, since Premiere applies it to what is typed.
    """
    if nest_name and type_name:
        caps_lock_was_on = caps_lock_is_on()
        if caps_lock_was_on:
            toggle_caps_lock()
        try:
            if not _type_into_native_dialog(nest_name):
                return False
        finally:
            if caps_lock_was_on:
                # Premiere reads the key state as it processes the typed characters, a moment later.
                time.sleep(0.2)
                toggle_caps_lock()
    return send_native_shortcut(PremiereCommandShortcut(vk=0x0D))  # Enter


def schedule_native_nest_dialog_confirmation(palette, premiere_hwnd: int, nest_name: str, on_confirmed=None, *, type_name: bool = True) -> None:
    premiere_process_id = native_window_process_id(premiere_hwnd)
    if premiere_process_id is None:
        return

    deadline = time.monotonic() + 3.0

    def poll():
        foreground_hwnd = foreground_window_handle_native()
        foreground_process_id = native_window_process_id(foreground_hwnd)
        if (
            foreground_hwnd
            and foreground_hwnd != premiere_hwnd
            and foreground_process_id == premiere_process_id
        ):
            confirmed = fill_and_confirm_native_nest_dialog(nest_name, type_name=type_name)
            if confirmed and on_confirmed is not None:
                on_confirmed()
            return
        if time.monotonic() >= deadline:
            return
        palette.root.after(50, poll)

    palette.root.after(100, poll)


NATIVE_NEST_ORGANIZE_POLL_MS = 750
NATIVE_NEST_ORGANIZE_TIMEOUT_SECONDS = 20.0


def schedule_native_nest_organization(palette, baseline_guids: list[str], nest_name: str, bin_name: str) -> None:
    """After Premiere's own Nest dialog was confirmed, poll the plugin until the new sequence exists,
    then have it renamed/filed into the bin (timeline.organizeNativeNest). This is the UXP-side
    replacement for the CEP worker's watchNativeNest, which the old bridge-file watch armed."""
    adapter = getattr(palette, "execution_adapter", None)
    if adapter is None or not hasattr(adapter, "organize_native_nest"):
        return
    deadline = time.monotonic() + NATIVE_NEST_ORGANIZE_TIMEOUT_SECONDS
    attempts = {"count": 0, "failures": 0}

    def poll():
        attempts["count"] += 1
        result = adapter.organize_native_nest(baseline_guids, nest_name, bin_name)
        if result is None:
            attempts["failures"] += 1
        elif result.get("found"):
            return
        if time.monotonic() >= deadline:
            return
        palette.root.after(NATIVE_NEST_ORGANIZE_POLL_MS, poll)

    palette.root.after(NATIVE_NEST_ORGANIZE_POLL_MS, poll)


NATIVE_DISPATCH_MIN_DELAY_MS = 80
NATIVE_DISPATCH_FOCUS_TIMEOUT_MS = 1500


def dispatch_when_window_foreground(palette, hwnd: int, dispatch, *, action: str) -> None:
    """Send a synthesized keystroke only once `hwnd` (Premiere) is actually the foreground window.

    activate_window_handle_native() asks for focus; Windows grants it asynchronously, so a keystroke
    sent a fixed 80 ms later can land before Premiere is in front. The old bridge-file watch hid
    this: on a machine with the CEP worker still installed its acknowledgement took a few hundred
    ms, and native Nest never missed. The wait is bounded and logged so a miss is diagnosable.
    """
    started = time.monotonic()

    def poll():
        fg = foreground_window_handle_native()
        foreground = fg == hwnd or (fg is not None and window_is_premiere(fg))
        waited_ms = (time.monotonic() - started) * 1000.0
        if foreground or waited_ms >= NATIVE_DISPATCH_FOCUS_TIMEOUT_MS:
            dispatch()
            return
        palette.root.after(30, poll)

    palette.root.after(NATIVE_DISPATCH_MIN_DELAY_MS, poll)


VK_TAB = 0x09


def fill_and_confirm_native_add_tracks_dialog(*, need_video: bool, need_audio: bool) -> bool:
    """Drive Premiere's own "Add Tracks..." dialog (opened separately via cmd.sequence.addtracks)
    to add only the track type(s) actually needed.

    Host-confirmed layout: it opens with the video Amount field focused and its default "1"
    pre-selected; two Tabs from there land on the audio Amount field, also pre-selected; Enter
    confirms from either field. Zeroing out the Amount for a track type that isn't needed is what
    keeps this from creating an extra, unused track every time.
    """
    if not need_video and not send_native_keyboard_text("0"):
        return False
    if not send_native_shortcut(PremiereCommandShortcut(vk=VK_TAB)):
        return False
    if not send_native_shortcut(PremiereCommandShortcut(vk=VK_TAB)):
        return False
    if not need_audio and not send_native_keyboard_text("0"):
        return False
    return send_native_shortcut(PremiereCommandShortcut(vk=0x0D))  # Enter


def schedule_native_add_tracks_dialog(palette, premiere_hwnd: int, *, need_video: bool, need_audio: bool, on_done) -> None:
    """Send cmd.sequence.addtracks, wait for its dialog to take the foreground, then fill and
    confirm it. Calls on_done(True) only once the dialog was actually driven; on_done(False) for
    every other case (shortcut not bound, send failed, dialog never appeared) so the caller can
    fall back to accepting whatever the original insertion already produced instead of hanging.
    """
    shortcut, _shortcut_file = find_premiere_command_shortcut("cmd.sequence.addtracks")
    if shortcut is None:
        on_done(False)
        return
    if not IS_WINDOWS:
        def _worker():
            ok = neutron_win32.run_add_tracks_dialog(
                shortcut.vk,
                ctrl=bool(shortcut.ctrl),
                alt=bool(shortcut.alt),
                shift=bool(shortcut.shift),
                need_video=need_video,
                need_audio=need_audio,
            )
            print(f"[AddTracks/Neutron] ok={ok} need_video={need_video} need_audio={need_audio}", flush=True)
            palette.root.post(lambda: on_done(ok))
        threading.Thread(target=_worker, daemon=True).start()
        return
    premiere_process_id = native_window_process_id(premiere_hwnd)
    if premiere_process_id is None:
        on_done(False)
        return
    if not send_native_shortcut(shortcut):
        on_done(False)
        return

    deadline = time.monotonic() + 3.0

    def poll():
        foreground_hwnd = foreground_window_handle_native()
        foreground_process_id = native_window_process_id(foreground_hwnd)
        if (
            foreground_hwnd
            and foreground_hwnd != premiere_hwnd
            and foreground_process_id == premiere_process_id
        ):
            confirmed = fill_and_confirm_native_add_tracks_dialog(need_video=need_video, need_audio=need_audio)
            if not confirmed:
                on_done(False)
                return
            # Sending Enter only means the keystroke was dispatched, not that Premiere has finished
            # acting on it - a real host test showed the very next insertion still landing on a
            # reused track because the new one hadn't actually been created yet by the time it ran.
            # Wait for the dialog to actually close (foreground back on Premiere's own main window)
            # before telling the caller it's safe to insert.
            settle_deadline = time.monotonic() + 2.0

            def wait_for_dialog_close():
                if foreground_window_handle_native() == premiere_hwnd:
                    on_done(True)
                    return
                if time.monotonic() >= settle_deadline:
                    on_done(True)
                    return
                palette.root.after(50, wait_for_dialog_close)

            palette.root.after(50, wait_for_dialog_close)
            return
        if time.monotonic() >= deadline:
            on_done(False)
            return
        palette.root.after(50, poll)

    palette.root.after(100, poll)

@dataclass(frozen=True)
class IndexedItem:
    payload: dict
    normalized_name: str
    tokens: tuple[str, ...]
    item_type: str
    load_order: int


def choose_window_position_near_pointer(
    *,
    pointer_x: int,
    pointer_y: int,
    window_width: int,
    window_height: int,
    screen_width: int,
    screen_height: int,
    reserve_height: int = 0,
    margin: int = POINTER_WINDOW_MARGIN,
    vertical_gap: int = POINTER_VERTICAL_GAP,
) -> tuple[int, int]:
    min_x = margin
    max_x = max(margin, screen_width - window_width - margin)
    x = max(min_x, min(pointer_x - (window_width // 2), max_x))

    preferred_y = pointer_y - window_height - vertical_gap
    below_y = pointer_y + vertical_gap
    min_y = margin
    # The window opens compact and grows downward as results appear, so the bottom limit is
    # set by the room the full list needs (reserve_height), not by the compact height alone.
    max_y = max(margin, screen_height - max(window_height, reserve_height) - margin)
    if preferred_y >= min_y:
        y = preferred_y
    else:
        y = min(below_y, max_y)
    y = max(min_y, min(y, max_y))
    return x, y


@dataclass(frozen=True)
class LoaderSnapshot:
    effects: tuple[dict, ...]
    presets: tuple[dict, ...]
    project_items: tuple[dict, ...]
    favorite_items: tuple[dict, ...]
    generic_items: tuple[dict, ...]
    all_items: tuple[dict, ...]
    indexed_items: tuple[IndexedItem, ...]
    exact_name_map: dict[str, tuple[int, ...]]
    prefix_map: dict[str, tuple[int, ...]]
    token_prefix_map: dict[str, tuple[int, ...]]
    trigram_map: dict[str, tuple[int, ...]]
    source: str
    mtimes: dict[str, float]
    connection_state: str
    load_issues: tuple[str, ...]

    @property
    def count(self) -> int:
        return len(self.effects)

    @property
    def preset_count(self) -> int:
        return len(self.presets)

    @property
    def project_item_count(self) -> int:
        return len(self.project_items)

    @property
    def favorite_item_count(self) -> int:
        return len(self.favorite_items)

    @property
    def generic_item_count(self) -> int:
        return len(self.generic_items)


SLASH_COMMAND_CATEGORIES: dict[str, str | None] = {
    "video": "Video", "vid": "Video", "v": "Video",
    "audio": "Audio", "aud": "Audio", "a": "Audio",
    "trans": "Transicoes", "transition": "Transicoes", "transitions": "Transicoes",
    "transicao": "Transicoes", "transicoes": "Transicoes", "t": "Transicoes",
    "pset": "Presets", "preset": "Presets", "presets": "Presets", "p": "Presets",
    "proj": "Projeto", "project": "Projeto", "projeto": "Projeto",
    "fav": "Favoritos", "favorite": "Favoritos", "favorites": "Favoritos",
    "favorito": "Favoritos", "favoritos": "Favoritos", "f": "Favoritos",
    "new": "Novo", "novo": "Novo", "n": "Novo",
    "all": None, "todos": None, "clear": None,
}


def parse_slash_command(query: str) -> tuple[str, str | None, bool]:
    """Detects a leading "/command" token in the raw search text.

    Returns (effective_query, category, matched). `matched` is False when no
    recognized command is present, in which case `category` should be
    ignored entirely (the caller must leave the active category filter as-is,
    so plain typing never overrides a pill click or an earlier command).
    """
    stripped = query.lstrip()
    if not stripped.startswith("/"):
        return query, None, False

    parts = stripped[1:].split(None, 1)
    if not parts:
        return query, None, False

    word = parts[0].lower()
    if word not in SLASH_COMMAND_CATEGORIES:
        return query, None, False

    remainder = parts[1] if len(parts) > 1 else ""
    return remainder, SLASH_COMMAND_CATEGORIES[word], True


SLASH_COMMAND_HINTS_SPEC: tuple[tuple[str, str, str, str], ...] = (
    ("/v", "/v ", "slash_cmd_video", "Video"),
    ("/a", "/a ", "slash_cmd_audio", "Audio"),
    ("/t", "/t ", "slash_cmd_transitions", "Transicoes"),
    ("/p", "/p ", "slash_cmd_presets", "Presets"),
    ("/f", "/f ", "slash_cmd_favorites", "Favoritos"),
    ("/n", "/n ", "slash_cmd_new_items", "Novo"),
    ("/proj", "/proj ", "slash_cmd_project", "Projeto"),
    ("/l", "/l ", "slash_cmd_labels", "Todos"),
    ("/all", "/all ", "slash_cmd_all", "Todos"),
)


def build_slash_command_hints(raw_query: str) -> list[dict]:
    """Return autocomplete rows when the user types `/` (before entering a space)."""
    stripped = str(raw_query or "").lstrip()
    if not stripped.startswith("/") or " " in stripped:
        return []
    prefix = stripped.lower()
    items: list[dict] = []
    for name, insert_text, desc_key, category in SLASH_COMMAND_HINTS_SPEC:
        desc = tr(desc_key)
        if prefix == "/" or name.startswith(prefix) or prefix[1:] in normalize_search_text(desc):
            items.append({
                "type": "slash_command",
                "name": name,
                "command": insert_text,
                "description": desc,
                "category": category,
            })
    return items


_PARAMETRIC_NUM_RE = re.compile(
    r"^(op|opacity|opacidade|sc|scale|escala|rot|rotation|rotacao|rotação)\s+(-?\d+(?:[.,]\d+)?)\s*%?°?$",
    re.IGNORECASE,
)
_REMOVE_NAMED_RE = re.compile(r"^(?:rm|remove|remover)\s+(.+)$", re.IGNORECASE)


def parse_parametric_command(query: str) -> dict | None:
    """Parse inline timeline commands like `op 50`, `sc 110`, `rot 90`, `rm Gaussian Blur`."""
    stripped = str(query or "").strip()
    if not stripped:
        return None
    m = _PARAMETRIC_NUM_RE.match(stripped)
    if m:
        verb = m.group(1).lower()
        raw_num = m.group(2).replace(",", ".")
        try:
            value = float(raw_num)
        except ValueError:
            return None
        fmt = str(int(value)) if value.is_integer() else f"{value:g}"
        if verb in {"op", "opacity", "opacidade"}:
            clamped = max(0.0, min(100.0, value))
            fmt = str(int(clamped)) if clamped.is_integer() else f"{clamped:g}"
            return {
                "type": "timeline_action",
                "action": "set_intrinsic_param",
                "param": "opacity",
                "value": clamped,
                "name": tr("timeline_action_set_opacity", value=fmt),
                "category": "Timeline",
            }
        if verb in {"sc", "scale", "escala"}:
            clamped = max(0.0, min(1000.0, value))
            fmt = str(int(clamped)) if clamped.is_integer() else f"{clamped:g}"
            return {
                "type": "timeline_action",
                "action": "set_intrinsic_param",
                "param": "scale",
                "value": clamped,
                "name": tr("timeline_action_set_scale", value=fmt),
                "category": "Timeline",
            }
        if verb in {"rot", "rotation", "rotacao", "rotação"}:
            clamped = max(-3600.0, min(3600.0, value))
            fmt = str(int(clamped)) if clamped.is_integer() else f"{clamped:g}"
            return {
                "type": "timeline_action",
                "action": "set_intrinsic_param",
                "param": "rotation",
                "value": clamped,
                "name": tr("timeline_action_set_rotation", value=fmt),
                "category": "Timeline",
            }
    rm_match = _REMOVE_NAMED_RE.match(stripped)
    if rm_match:
        target = rm_match.group(1).strip()
        if len(target) >= 2 and target.lower() not in {"all", "todos", "video", "vídeo", "audio", "áudio"}:
            return {
                "type": "timeline_action",
                "action": "remove_effects",
                "scope": "all",
                "effectName": target,
                "name": tr("timeline_action_remove_named", name=target),
                "category": "Timeline",
            }
    return None


LABEL_COMMAND_WORDS = {"l", "label", "labels", "lbl", "etiqueta", "etiquetas", "rotulo", "rotulos"}
# Label names and colors are user-configurable. They are loaded from the same
# Premiere profile that owns the active keyboard-shortcut preset.
DEFAULT_LABEL_NAMES = (
    "Violet", "Iris", "Caribbean", "Lavender", "Cerulean", "Forest", "Rose", "Mango",
    "Purple", "Blue", "Teal", "Magenta", "Tan", "Green", "Brown", "Yellow",
)
_label_preferences_cache: tuple[Path | None, int | None, tuple[dict, ...]] | None = None


def invalidate_label_preferences_cache() -> None:
    global _label_preferences_cache
    _label_preferences_cache = None


def premiere_label_color_to_hex(raw_value) -> str:
    try:
        packed = int(str(raw_value).strip()) & 0xFFFFFF
    except (TypeError, ValueError):
        return "#808080"
    red = packed & 0xFF
    green = (packed >> 8) & 0xFF
    blue = (packed >> 16) & 0xFF
    return f"#{red:02X}{green:02X}{blue:02X}"


def load_premiere_label_preferences() -> tuple[dict, ...]:
    global _label_preferences_cache
    kys_file = find_premiere_kys_file()
    prefs_file = kys_file.parent.parent / "Adobe Premiere Pro Prefs" if kys_file else None
    try:
        mtime_ns = prefs_file.stat().st_mtime_ns if prefs_file and prefs_file.exists() else None
    except OSError:
        mtime_ns = None
    if _label_preferences_cache and _label_preferences_cache[:2] == (prefs_file, mtime_ns):
        return _label_preferences_cache[2]

    names = list(DEFAULT_LABEL_NAMES)
    colors = ["#808080"] * LABEL_COLOR_COUNT
    if prefs_file and mtime_ns is not None:
        try:
            root = ET.parse(prefs_file).getroot()
            values = {element.tag: (element.text or "") for element in root.iter()}
            for index in range(LABEL_COLOR_COUNT):
                names[index] = values.get(f"BE.Prefs.LabelNames.{index}", names[index]) or names[index]
                colors[index] = premiere_label_color_to_hex(values.get(f"BE.Prefs.LabelColors.{index}"))
        except (OSError, ET.ParseError):
            pass

    items = tuple({
        "name": names[index], "category": "Label", "type": "label_color",
        "labelIndex": index, "labelColor": colors[index],
    } for index in range(LABEL_COLOR_COUNT))
    _label_preferences_cache = (prefs_file, mtime_ns, items)
    return items


def parse_label_command(query: str) -> str | None:
    """Return the optional color filter after a label command or alias."""
    stripped = query.strip()
    if not stripped:
        return None
    command_text = stripped[1:] if stripped.startswith("/") else stripped
    parts = command_text.split(None, 1)
    command_word = normalize_search_text(parts[0]) if parts else ""
    if command_word not in LABEL_COMMAND_WORDS:
        return None
    return parts[1] if len(parts) > 1 else ""


def build_label_color_items(filter_text: str) -> list[dict]:
    items = [{
        "name": tr("label_select_group"),
        "searchText": "Select current label group Selecionar grupo da label atual",
        "category": "Label",
        "type": "label_group_action",
        "action": "select_label_group",
    }]
    items.extend(dict(item) for item in load_premiere_label_preferences())
    if filter_text:
        normalized = normalize_search_text(filter_text)
        items = [item for item in items if normalized in normalize_search_text(item.get("searchText") or item["name"])]
    return items


def resolve_action_query_items(loader, query: str, *, limit: int = RESULT_LIMIT, alias_entries: list[dict] | None = None) -> tuple[dict, ...]:
    """Resolve aliases and product commands to the same items used by search actions."""
    resolved = resolve_alias_query(query, alias_entries)
    label_filter = parse_label_command(resolved)
    if label_filter is not None:
        return tuple(build_label_color_items(label_filter)[:limit])
    search_query, _category, _matched = parse_slash_command(resolved)
    return tuple(loader.search(search_query, limit=limit).items)


def build_alias_target_catalog(loader) -> list[dict[str, str]]:
    """Build stable, user-selectable alias targets from the product action catalog."""
    targets = [
        {"name": "Nest", "category": "FX.palette", "query": "Nest", "kind": "actions"},
        {"name": tr("label_select_group"), "category": "Labels", "query": "L", "kind": "labels"},
    ]
    targets.extend({
        "name": str(label["name"]), "category": "Labels", "query": f'L {label["name"]}', "kind": "labels",
    } for label in load_premiere_label_preferences())
    kind_by_type = {
        "video": "video_effects",
        "audio": "audio_effects",
        "transition_video": "transitions",
        "transition_audio": "transitions",
        "preset": "presets",
        "favorite_item": "favorites",
        "generic_item": "generic_items",
    }
    for item in loader.snapshot.all_items:
        name = str(item.get("name", "")).strip()
        item_type = str(item.get("type", ""))
        if not name or item_type in {"project_item", "label_color", "label_group_action", "timeline_action"}:
            continue
        targets.append({
            "name": name,
            "category": str(item.get("category") or item_type or "FX.palette"),
            "query": name,
            "kind": kind_by_type.get(item_type, "actions"),
        })
    unique: dict[str, dict[str, str]] = {}
    for target in targets:
        unique.setdefault(normalize_search_text(target["query"]), target)
    return sorted(unique.values(), key=lambda item: (normalize_search_text(item["category"]), normalize_search_text(item["name"])))


def normalize_search_text(value: str) -> str:
    ascii_value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", ascii_value.lower()).strip()


def tokenize_search_text(value: str) -> tuple[str, ...]:
    normalized = normalize_search_text(value)
    if not normalized:
        return ()
    return tuple(token for token in re.split(r"[^a-z0-9]+", normalized) if token)


def iter_prefixes(value: str, max_len: int = 4):
    normalized = normalize_search_text(value)
    if not normalized:
        return
    for length in range(1, min(len(normalized), max_len) + 1):
        yield normalized[:length]


def make_trigrams(value: str) -> tuple[str, ...]:
    normalized = normalize_search_text(value)
    if len(normalized) < 3:
        return ()
    return tuple(normalized[idx:idx + 3] for idx in range(len(normalized) - 2))


def freeze_id_lists(mapping: dict[str, list[int]]) -> dict[str, tuple[int, ...]]:
    return {key: tuple(values) for key, values in mapping.items()}


def filter_key_for_item_type(item_type: str) -> str:
    if item_type in FILTER_PALETTE:
        return item_type
    return ITEM_TYPE_FILTER_KEYS.get(item_type, "Todos")


def get_filter_palette_color(filter_key: str) -> str:
    return FILTER_PALETTE.get(filter_key, FILTER_PALETTE["Todos"])


def derive_connection_state(*, source: str, load_issues: tuple[str, ...]) -> str:
    if source == "fallback":
        if load_issues:
            return "problem"
        return "offline"
    if load_issues:
        return "problem"
    return "connected"


class EffectsLoader:
    def __init__(self, paths: DataPaths | None = None):
        self.paths = paths or DataPaths()
        self._lock = threading.Lock()
        self._reload_lock = threading.Lock()
        self._reload_inflight = False
        self._reload_pending = False
        self._reload_force = False
        self._snapshot = self._build_snapshot(force_reload=True)

    @property
    def snapshot(self) -> LoaderSnapshot:
        with self._lock:
            return self._snapshot

    @property
    def source(self) -> str:
        return self.snapshot.source

    @property
    def count(self) -> int:
        return self.snapshot.count

    @property
    def preset_count(self) -> int:
        return self.snapshot.preset_count

    @property
    def project_item_count(self) -> int:
        return self.snapshot.project_item_count

    @property
    def favorite_item_count(self) -> int:
        return self.snapshot.favorite_item_count

    @property
    def generic_item_count(self) -> int:
        return self.snapshot.generic_item_count

    def current_mtimes(self) -> dict[str, float]:
        return {
            "uxp_transitions": self._safe_mtime(self.paths.uxp_transitions_file),
            "uxp_favorites": self._safe_mtime(self.paths.uxp_favorites_file),
            "custom_favorites": self._safe_mtime(self.paths.custom_favorites_file),
            "uxp_effects": self._safe_mtime(self.paths.uxp_effects_file),
            "uxp_project_items": self._safe_mtime(self.paths.uxp_project_items_file),
            "uxp_presets": self._safe_mtime(self.paths.uxp_presets_file),
        }

    def needs_reload(self) -> bool:
        return self.current_mtimes() != self.snapshot.mtimes

    def request_refresh(self, root, on_ready, *, force: bool = False):
        with self._reload_lock:
            if self._reload_inflight:
                self._reload_pending = True
                self._reload_force = self._reload_force or force
                return
            if not force and not self.needs_reload():
                return
            self._reload_inflight = True
            self._reload_force = False

        def worker(force_reload: bool):
            snapshot = self._build_snapshot(force_reload=force_reload)

            def publish():
                try:
                    if self._publish_snapshot(snapshot):
                        on_ready(snapshot)
                finally:
                    self._finish_refresh(root, on_ready)

            root.after(0, publish)

        threading.Thread(target=worker, args=(force,), daemon=True).start()

    def _finish_refresh(self, root, on_ready):
        with self._reload_lock:
            pending = self._reload_pending
            force = self._reload_force
            self._reload_inflight = False
            self._reload_pending = False
            self._reload_force = False

        if pending:
            self.request_refresh(root, on_ready, force=force)

    def _publish_snapshot(self, snapshot: LoaderSnapshot) -> bool:
        with self._lock:
            if (
                snapshot.mtimes == self._snapshot.mtimes
                and snapshot.all_items == self._snapshot.all_items
                and snapshot.source == self._snapshot.source
                and snapshot.connection_state == self._snapshot.connection_state
                and snapshot.load_issues == self._snapshot.load_issues
            ):
                return False
            self._snapshot = snapshot
            return True

    def _build_snapshot(self, *, force_reload: bool = False) -> LoaderSnapshot:
        previous = self.snapshot if hasattr(self, "_snapshot") else None
        mtimes = self.current_mtimes()
        if not force_reload and previous and mtimes == previous.mtimes:
            return previous

        effects, source, effect_issues = self._load_effects()
        load_issues = list(effect_issues)
        if source == "fallback":
            presets = ()
            project_items = ()
            favorite_items = ()
            mtimes = {key: 0.0 for key in mtimes}
        else:
            presets, preset_issues = self._load_presets()
            project_items, project_item_issues = self._load_project_items()
            favorite_items, favorite_issues = self._load_favorites()
            load_issues.extend(preset_issues)
            load_issues.extend(project_item_issues)
            load_issues.extend(favorite_issues)

        generic_items = tuple(dict(item) for item in GENERIC_ITEMS)
        timeline_actions = tuple(dict(item) for item in TIMELINE_ACTIONS)
        combo_items = tuple(combos.combo_to_catalog_item(c) for c in load_combo_entries())
        all_items = effects + presets + project_items + favorite_items + generic_items + timeline_actions + combo_items
        indexed_items, exact_name_map, prefix_map, token_prefix_map, trigram_map = self._build_indexes(all_items)

        return LoaderSnapshot(
            effects=effects,
            presets=presets,
            project_items=project_items,
            favorite_items=favorite_items,
            generic_items=generic_items,
            all_items=all_items,
            indexed_items=indexed_items,
            exact_name_map=exact_name_map,
            prefix_map=prefix_map,
            token_prefix_map=token_prefix_map,
            trigram_map=trigram_map,
            source=source,
            mtimes=mtimes,
            connection_state=derive_connection_state(source=source, load_issues=tuple(load_issues)),
            load_issues=tuple(load_issues),
        )

    def _load_effects(self) -> tuple[tuple[dict, ...], str, tuple[str, ...]]:
        """Video/audio effects plus video transitions, straight from the plugin's own catalogs.

        Both files are written by PremiereUxpExecutionAdapter on every plugin connection. Until the
        plugin has connected at least once on this machine, neither exists and the palette shows the
        small built-in fallback list - previously this also required the *CEP* worker's
        premiere_effects.json to exist, so a fresh install without the old CEP product never left
        fallback mode no matter what the UXP plugin reported.
        """
        issues: list[str] = []
        effects: list[dict] = []
        if self.paths.uxp_effects_file.exists():
            try:
                with open(self.paths.uxp_effects_file, encoding="utf-8") as file_obj:
                    data = json.load(file_obj)
                effects = [
                    {"name": item["name"], "category": item.get("category", ""), "type": item.get("type", "video")}
                    for item in data.get("effects", [])
                    if item.get("name") and item.get("type") in {"video", "audio"}
                ]
            except Exception as exc:
                print(f"[Efeitos] Erro ao ler catalogo UXP: {exc}")
                issues.append(f"effects:{exc}")

        transitions: list[dict] = []
        if self.paths.uxp_transitions_file.exists():
            try:
                with open(self.paths.uxp_transitions_file, encoding="utf-8") as file_obj:
                    data = json.load(file_obj)
                # Each entry carries its exact matchName, so picking it can only apply that one
                # transition - there is no display-name guessing anywhere on this path.
                transitions = [
                    {
                        "name": item["name"],
                        "category": item.get("category", "Transicoes > Video"),
                        "type": "transition_video",
                        "matchName": item["matchName"],
                    }
                    for item in data.get("transitions", [])
                    if item.get("name") and item.get("matchName")
                ]
            except Exception as exc:
                print(f"[Transicoes] Erro ao ler catalogo UXP: {exc}")
                issues.append(f"transitions:{exc}")

        if not effects and not transitions:
            fallback = tuple(dict(item, type=item.get("type", "video")) for item in FALLBACK_EFFECTS)
            return fallback, "fallback", tuple(issues)
        print(f"[Efeitos] {len(effects)} efeitos e {len(transitions)} transicoes do catalogo UXP")
        return tuple(effects + transitions), "uxp", tuple(issues)

    def _load_presets(self) -> tuple[tuple[dict, ...], tuple[str, ...]]:
        source_file = self.paths.uxp_presets_file
        if not source_file.exists():
            return (), ()
        try:
            with open(source_file, encoding="utf-8") as file_obj:
                data = json.load(file_obj)
            presets = []
            for preset in data.get("presets", []):
                presets.append({
                    "name": preset["name"],
                    "category": preset.get("category", "Presets"),
                    "type": "preset",
                    "filterPresets": preset.get("filterPresets", []),
                })
            print(f"[Presets] {len(presets)} carregados")
            return tuple(presets), ()
        except Exception as exc:
            print(f"[Presets] Erro ao ler: {exc}")
            return (), (f"presets:{exc}",)

    def _load_project_items(self) -> tuple[tuple[dict, ...], tuple[str, ...]]:
        source_file = self.paths.uxp_project_items_file
        if not source_file.exists():
            return (), ()
        try:
            with open(source_file, encoding="utf-8") as file_obj:
                data = json.load(file_obj)
            items = []
            for item in data.get("items", []):
                items.append({
                    "name": item["name"],
                    "category": item.get("category", "Projeto"),
                    "type": "project_item",
                    "nodeId": item.get("nodeId", ""),
                    "itemType": item.get("itemType", ""),
                    "isSequence": item.get("isSequence", False),
                    "treePath": item.get("treePath", ""),
                    "mediaPath": item.get("mediaPath", ""),
                })
            print(f"[Projeto] {len(items)} itens carregados")
            return tuple(items), ()
        except Exception as exc:
            print(f"[Projeto] Erro ao ler: {exc}")
            return (), (f"project_items:{exc}",)

    def _load_favorites(self) -> tuple[tuple[dict, ...], tuple[str, ...]]:
        # Written by PremiereUxpExecutionAdapter whenever the bundled template project is open,
        # merged with quick local media favorites curated directly from Settings > General.
        items: list[dict] = []
        issues: list[str] = []
        seen_media_paths: set[str] = set()

        source_file = self.paths.uxp_favorites_file
        if source_file.exists():
            try:
                with open(source_file, encoding="utf-8") as file_obj:
                    data = json.load(file_obj)
                for item in data.get("items", []):
                    media_path = str(item.get("mediaPath", "") or "").strip()
                    if media_path:
                        seen_media_paths.add(os.path.normcase(os.path.normpath(media_path)))
                    items.append({
                        "name": item["name"],
                        "category": item.get("category", "Favoritos"),
                        "type": "favorite_item",
                        "favoriteType": item.get("favoriteType", ""),
                        "sourceProjectPath": item.get("sourceProjectPath", ""),
                        "sourceTreePath": item.get("sourceTreePath", ""),
                        "mediaPath": media_path,
                        "sequenceID": item.get("sequenceID", ""),
                        "isSequence": item.get("isSequence", False),
                        "itemType": item.get("itemType", ""),
                    })
            except Exception as exc:
                print(f"[Favoritos] Erro ao ler: {exc}")
                issues.append(f"favorites:{exc}")

        for custom in load_custom_favorites(self.paths.custom_favorites_file):
            norm_path = os.path.normcase(os.path.normpath(custom["mediaPath"]))
            if norm_path in seen_media_paths:
                continue
            seen_media_paths.add(norm_path)
            items.append({
                "name": custom["name"],
                "category": "Favoritos",
                "type": "favorite_item",
                "favoriteType": "media",
                "sourceProjectPath": "",
                "sourceTreePath": custom["mediaPath"],
                "mediaPath": custom["mediaPath"],
                "sequenceID": "",
                "isSequence": False,
                "itemType": "custom_media",
            })

        if items:
            print(f"[Favoritos] {len(items)} itens carregados")
        return tuple(items), tuple(issues)

    def _build_indexes(self, items: tuple[dict, ...]):
        indexed_items: list[IndexedItem] = []
        exact_name_map: dict[str, list[int]] = {}
        prefix_map: dict[str, list[int]] = {}
        token_prefix_map: dict[str, list[int]] = {}
        trigram_map: dict[str, list[int]] = {}

        for idx, item in enumerate(items):
            search_text = item.get("searchText") or item.get("name", "")
            normalized_name = normalize_search_text(search_text)
            tokens = tokenize_search_text(search_text)
            indexed = IndexedItem(
                payload=item,
                normalized_name=normalized_name,
                tokens=tokens,
                item_type=item.get("type", ""),
                load_order=idx,
            )
            indexed_items.append(indexed)
            exact_name_map.setdefault(normalized_name, []).append(idx)
            for prefix in iter_prefixes(normalized_name):
                prefix_map.setdefault(prefix, []).append(idx)
            for token in tokens:
                for prefix in iter_prefixes(token):
                    token_prefix_map.setdefault(prefix, []).append(idx)
            for trigram in set(make_trigrams(normalized_name)):
                trigram_map.setdefault(trigram, []).append(idx)

        return (
            tuple(indexed_items),
            freeze_id_lists(exact_name_map),
            freeze_id_lists(prefix_map),
            freeze_id_lists(token_prefix_map),
            freeze_id_lists(trigram_map),
        )

    def search(self, query: str, *, type_filters: set[str] | None = None, limit: int = RESULT_LIMIT) -> SearchResultSet:
        snapshot = self.snapshot
        query = resolve_alias_query(query)
        normalized_query = normalize_search_text(query)
        if not normalized_query:
            return SearchResultSet(items=(), match_infos=(), total_count=0, visible_count=0, query="")

        allowed_types = set(type_filters) if type_filters else None
        prefix_key = normalized_query[:4]
        score_map: dict[int, tuple[float, tuple[tuple[int, int], ...]]] = {}

        def is_allowed(idx: int) -> bool:
            if allowed_types is None:
                return True
            return snapshot.indexed_items[idx].item_type in allowed_types

        def record(idx: int, score: float, ranges: tuple[tuple[int, int], ...]):
            if idx not in score_map:
                score_map[idx] = (score, ranges)

        # Tier 1 — exact name (1000)
        for idx in snapshot.exact_name_map.get(normalized_query, ()):
            if is_allowed(idx):
                name = snapshot.indexed_items[idx].normalized_name
                record(idx, 1000.0, ((0, len(name)),))

        # Tier 2 — full-name prefix (900)
        for idx in snapshot.prefix_map.get(prefix_key, ()):
            if not is_allowed(idx):
                continue
            if snapshot.indexed_items[idx].normalized_name.startswith(normalized_query):
                record(idx, 900.0, ((0, len(normalized_query)),))

        # Tier 3 — token prefix (800)
        for idx in snapshot.token_prefix_map.get(prefix_key, ()):
            if not is_allowed(idx):
                continue
            item = snapshot.indexed_items[idx]
            for token in item.tokens:
                if token.startswith(normalized_query):
                    pos = item.normalized_name.find(token)
                    ranges = ((pos, pos + len(normalized_query)),) if pos >= 0 else ()
                    record(idx, 800.0, ranges)
                    break

        # Tier 3.5 — multi-token out-of-order match (750–760)
        query_tokens = tokenize_search_text(normalized_query)
        if len(query_tokens) >= 2:
            for idx in range(len(snapshot.indexed_items)):
                if idx in score_map or not is_allowed(idx):
                    continue
                item = snapshot.indexed_items[idx]
                cat_norm = ""
                matched_all = True
                all_in_name = True
                token_ranges: list[tuple[int, int]] = []
                for qtok in query_tokens:
                    pos = item.normalized_name.find(qtok)
                    if pos >= 0:
                        token_ranges.append((pos, pos + len(qtok)))
                        continue
                    all_in_name = False
                    if not cat_norm:
                        cat_norm = normalize_search_text(str(item.payload.get("category") or ""))
                    if qtok not in cat_norm:
                        matched_all = False
                        break
                if matched_all:
                    token_ranges.sort()
                    record(idx, 760.0 if all_in_name else 750.0, tuple(token_ranges))

        # Tier 4 — substring / trigram (700)
        if len(normalized_query) >= 3:
            trigram_groups = []
            for trigram in set(make_trigrams(normalized_query)):
                ids = snapshot.trigram_map.get(trigram)
                if not ids:
                    trigram_groups = []
                    break
                trigram_groups.append(set(ids))
            contains_candidates = list(set.intersection(*trigram_groups)) if trigram_groups else []
        else:
            contains_candidates = list(range(len(snapshot.indexed_items)))

        for idx in contains_candidates:
            if not is_allowed(idx):
                continue
            item = snapshot.indexed_items[idx]
            pos = item.normalized_name.find(normalized_query)
            if pos >= 0:
                record(idx, 700.0, ((pos, pos + len(normalized_query)),))

        # Tier 5 — fuzzy (0–699), only when rapidfuzz is available
        if HAS_RAPIDFUZZ and len(normalized_query) >= 2:
            for idx in range(len(snapshot.indexed_items)):
                if idx in score_map or not is_allowed(idx):
                    continue
                item = snapshot.indexed_items[idx]
                raw_score = _rf_fuzz.WRatio(normalized_query, item.normalized_name)
                if raw_score < FUZZY_THRESHOLD:
                    continue
                try:
                    alignment = _rf_fuzz.partial_ratio_alignment(normalized_query, item.normalized_name)
                    ranges = ((alignment.dest_start, alignment.dest_end),)
                except Exception:
                    ranges = ()
                record(idx, raw_score * (699.0 / 100.0), ranges)

        usage_stats = load_usage_stats()

        def sort_key(idx: int):
            item = snapshot.indexed_items[idx]
            bonus = frecency.frecency_bonus(frecency.item_key(item.payload), usage_stats)
            return (-(score_map[idx][0] + bonus), len(item.normalized_name), item.load_order)

        ranked_ids = sorted(score_map.keys(), key=sort_key)
        visible_ids = ranked_ids[:limit]
        visible_match_infos = tuple(
            MatchInfo(score=score_map[idx][0], ranges=score_map[idx][1])
            for idx in visible_ids
        )
        return SearchResultSet(
            items=tuple(snapshot.indexed_items[idx].payload for idx in visible_ids),
            match_infos=visible_match_infos,
            total_count=len(ranked_ids),
            visible_count=len(visible_ids),
            query=normalized_query,
        )

    @staticmethod
    def _safe_mtime(file_path: Path) -> float:
        try:
            return file_path.stat().st_mtime
        except Exception:
            return 0.0


class _UnavailableExecutionAdapter:
    """Returned when the UXP transport server cannot start (e.g. its port is already bound).

    Keeps the companion usable - search palette, catalogs and global shortcuts all still work -
    while every Premiere action fails closed with a clear status, instead of silently falling
    back to the CEP bridge (removed as a runtime path once UXP reached parity, see STATUS.md).
    """

    backend_name = "unavailable"

    def __init__(self, reason: str = ""):
        self._reason = reason

    def execute(self, effect: dict) -> float:
        return time.time()

    def poll_status(self, timestamp: float | None) -> str | None:
        return "error_not_connected"

    @staticmethod
    def is_terminal(status: str | None) -> bool:
        return bool(status and str(status).startswith("error"))

    @staticmethod
    def is_success(status: str | None) -> bool:
        return False

    def diagnostics(self) -> dict:
        return {"backend": self.backend_name, "reason": self._reason}


def watched_data_directories(paths: DataPaths) -> list[Path]:
    """Directories the file watcher must observe: just the companion's own data folder."""
    try:
        paths.data_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return [paths.data_dir]


def create_execution_adapter():
    """The UXP transport (TECHNICAL_PLAN.md stage 5) is the only Premiere execution backend.

    The CEP bridge fallback was removed once UXP reached parity for everything the product uses
    (STATUS.md). If the UXP adapter cannot start, return a stub that fails every action closed
    rather than silently degrading to a backend nothing is listening on.
    """
    # QWebSocketServer needs a running Qt event loop to ever fire a signal, so this
    # only applies when the Qt UI actually created a QApplication.
    qt_app_running = HAS_QT and QtWidgets.QApplication.instance() is not None
    if not (HAS_UXP_ADAPTER and qt_app_running):
        return _UnavailableExecutionAdapter(
            "UXP adapter unavailable (requires the Qt UI and companion/uxp_execution_adapter.py)"
        )
    try:
        return PremiereUxpExecutionAdapter()
    except Exception as error:
        print(f"[Aviso] Falha ao iniciar o adapter UXP: {error}")
        return _UnavailableExecutionAdapter(str(error))


def bound_premiere_commands() -> frozenset[str]:
    """Every command with a shortcut in the profile the companion reads, from one parse."""
    return frozenset(command for names in load_premiere_shortcut_conflicts().values() for command in names)


def collect_diagnostics(palette) -> list[dict]:
    """The Diagnostics section's health checks: translated rows, each with its recommended action."""
    global _ACTIVE_PREMIERE_VERSION
    snapshot = palette.loader.snapshot
    premiere_running = premiere_is_running()
    catalog_healthy = snapshot.source != "fallback" and snapshot.count > 0 and not snapshot.load_issues
    adapter = palette.execution_adapter.diagnostics()
    if adapter.get("premiere_version"):
        _ACTIVE_PREMIERE_VERSION = str(adapter["premiere_version"])
    kys_file = find_premiere_kys_file()
    bound = bound_premiere_commands() if kys_file is not None else frozenset()
    bound_count = sum(1 for command in REQUIRED_PREMIERE_COMMANDS if command in bound)
    listener = getattr(palette, "hotkey_listener", None)
    specs = getattr(listener, "_specs", ())
    refused = len(getattr(listener, "_failed_spec_ids", ()))
    custom = sum(1 for spec in specs if spec.callback_name == "custom_action")
    if IS_WINDOWS:
        shortcuts_healthy = listener is not None and 1 in getattr(listener, "_registered_hotkey_ids", ()) and not refused
    else:
        xdg_data = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
        kde_toggle = (xdg_data / "applications" / "fxpalette-global-toggle.desktop").is_file()
        has_fallback = listener is not None and getattr(listener, "_fallback_hotkeys", None) is not None
        shortcuts_healthy = (kde_toggle or has_fallback) and not refused
    executor_healthy = adapter.get("backend") == "uxp"
    presets_known_missing = adapter.get("backend") == "uxp" and adapter.get("preset_catalog_available") is False

    catalog_details = tr("diag_catalog_details", count=snapshot.count, source=snapshot.source)
    if snapshot.load_issues:
        catalog_details += tr("diag_catalog_issues", count=len(snapshot.load_issues))
    if adapter.get("authenticated"):
        transport_details = tr("diag_uxp_connected", port=adapter.get("port"))
    elif adapter.get("listening"):
        transport_details = tr("diag_uxp_listening")
    else:
        transport_details = str(adapter.get("reason") or tr("diag_uxp_not_started"))

    def row(key, healthy, details, action=""):
        return {"key": key, "name": tr(f"diag_{key}"), "healthy": bool(healthy), "details": details,
                "recommendation": tr("diag_ready") if healthy else tr(f"diag_{key}_fix"), "action": action}

    return [
        row("premiere", premiere_running, tr("diag_premiere_running" if premiere_running else "diag_premiere_not_running")),
        row("catalog", catalog_healthy, catalog_details, "refresh_catalog" if not catalog_healthy else "open_data_folder"),
        row("uxp_transport", adapter.get("authenticated"), transport_details),
        row("shortcut_profile", kys_file is not None, str(kys_file or "—"), "open_shortcut_folder"),
        row("premiere_bindings", bound_count == len(REQUIRED_PREMIERE_COMMANDS),
            tr("diag_bindings_details", bound=bound_count, total=len(REQUIRED_PREMIERE_COMMANDS)),
            "configure_premiere_bindings" if bound_count < len(REQUIRED_PREMIERE_COMMANDS) else ""),
        row("global_shortcuts", shortcuts_healthy, tr("diag_shortcuts_details", count=custom, refused=refused),
            "edit_shortcuts"),
        row("executor", executor_healthy, str(adapter.get("backend", "unknown")).upper(), "open_data_folder"),
        # None means "not yet known" (the plugin's restore-from-token round trip is still
        # pending): healthy, rather than a false alarm on every start-up.
        row("preset_catalog", not presets_known_missing,
            tr("diag_preset_imported" if adapter.get("preset_catalog_available") else "diag_preset_not_imported"),
            "import_preset_catalog" if presets_known_missing else ""),
    ]


def execute_effect_through_adapter(palette, effect: dict) -> float:
    # The palette's own Settings > General checkbox is the only place this is user-facing;
    # EffectsLoader never puts "reconstructEasing" on a preset's own dict, so this is the sole
    # point deciding it before the adapter's own RECONSTRUCT_EASING_DEFAULT fallback would apply.
    if effect.get("type") == "preset" and "reconstructEasing" not in effect:
        effect = dict(effect, reconstructEasing=getattr(palette, "reconstruct_easing_enabled", RECONSTRUCT_EASING_DEFAULT))
    adapter = getattr(palette, "execution_adapter", None) or _UnavailableExecutionAdapter("no adapter on palette")
    return adapter.execute(effect)


def _begin_hotkey_apply(palette, effect: dict) -> bool:
    """Apply from a shortcut through the palette's own pipeline -- busy state, the free-track
    pre-check for insertions, result polling -- instead of firing and forgetting. A second
    shortcut while one is still in flight is ignored, as the palette ignores a second Enter."""
    if palette.apply_controller.state in {"busy", "success"}:
        return False
    palette._begin_apply(effect)
    return True


def execute_configured_hotkey_action(palette, action: dict) -> bool:
    """Execute one configured action while preserving Premiere's selection/focus."""
    action_type = str(action.get("type", "")).strip().lower()
    premiere_hwnd = foreground_window_handle_native()
    # When invoked while the palette is open, the palette itself owns focus.
    # Preserve the Premiere handle captured when the palette opened.
    if premiere_hwnd and premiere_is_focused():
        palette.window_controller.previous_handle = premiere_hwnd

    if action_type == "open_search":
        query = str(action.get("query", ""))
        palette.show()

        def fill_search():
            # The search field lives in QML; searchText is the alias Palette.qml exposes for it.
            palette.window.setProperty("searchText", query)
            palette._refresh_list()

        palette.root.after(0, fill_search)
        return True

    if action_type == "nest":
        effect = dict(next((item for item in TIMELINE_ACTIONS if item.get("action") == "nest"), {}))
        if not effect:
            return False
        effect.update({
            "nestMode": resolve_nest_mode("auto", getattr(palette, "execution_adapter", None)),
            "nestName": str(action.get("name", "")).strip(),
            "nestBin": DEFAULT_NEST_BIN,
        })
    elif action_type == "label":
        try:
            label_index = int(action.get("labelIndex"))
        except (TypeError, ValueError):
            return False
        if not 0 <= label_index < LABEL_COLOR_COUNT:
            return False
        effect = dict(load_premiere_label_preferences()[label_index])
    elif action_type == "select_label_group":
        effect = {
            "name": tr("label_select_group"),
            "type": "label_group_action",
            "action": "select_label_group",
        }
    elif action_type == "apply_search":
        query = str(action.get("query", "")).strip()
        if not query:
            return False
        items = resolve_action_query_items(palette.loader, query, limit=1)
        if not items:
            return False
        effect = dict(items[0])
        if effect.get("action") == "nest":
            effect.update({
                "nestMode": resolve_nest_mode("auto", getattr(palette, "execution_adapter", None)),
                "nestName": "",
                "nestBin": DEFAULT_NEST_BIN,
            })
        if effect.get("type") in {"transition_video", "transition_audio"}:
            effect["transitionPlacement"] = "auto"
    else:
        return False

    if effect.get("type") in {"label_color", "label_group_action"}:
        return bool(palette._execute_label_action(effect))
    if effect.get("type") == "timeline_action" and effect.get("action") == "nest":
        if effect.get("nestMode") == "premiere":
            return bool(palette._execute_timeline_action(effect))
    return _begin_hotkey_apply(palette, effect)


def write_safe(file_path: Path, content: str):
    tmp = file_path.with_suffix(file_path.suffix + ".tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(file_path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
        raise


def resolve_nest_mode(requested_mode: str, adapter=None) -> str:
    """"auto" -> "api" (the plugin's own createNest) or "premiere" (native Ctrl+/-style keystroke).

    Native Nest leaves a selection that spans more than one audio track unmerged, so the plugin is
    asked whether the current selection does; only a single-audio-track selection (or a failed
    check) takes the native route, and only when the user's profile actually binds
    cmd.clip.nestify - otherwise there is no keystroke to send.
    """
    if requested_mode in {"premiere", "api"}:
        return requested_mode
    if not IS_WINDOWS:
        return "api"
    if adapter is not None and hasattr(adapter, "has_multi_track_audio_selection"):
        if adapter.has_multi_track_audio_selection() is True:
            return "api"
    shortcut, _shortcut_file = find_premiere_command_shortcut("cmd.clip.nestify")
    return "premiere" if shortcut is not None else "api"


def format_apply_failure(status: str | None, message: str | None = None) -> str:
    """The status strip's text for a failed apply.

    `status` is the adapter's status string; `message` is the plugin's own error message when
    there was a round trip. The plugin wraps every thrown error as EXECUTION_FAILED, so for that
    status the message ("Select at least one video clip in the Timeline.") is the only reason the
    user can act on and is shown as is. The companion's own statuses (not connected, catalog not
    ready, identity mismatch, timeout) have their own translated text.
    """
    if not status or status == "error_timeout":
        return tr("status_no_response")
    keys = {
        "error_no_selection": "bridge_error_no_selection",
        "error_no_sequence": "bridge_error_no_sequence",
        "error_not_found": "bridge_error_not_found",
        "error_effect_not_found": "bridge_error_not_found",
        "error_transition_not_found": "bridge_error_not_found",
        "error_not_inserted": "bridge_error_not_inserted",
        "error_not_applied": "bridge_error_not_inserted",
        "error_template_missing": "bridge_error_template_missing",
        "error_create_failed": "bridge_error_create_failed",
        "error_not_supported": "bridge_error_not_supported",
        "error_command_unavailable": "bridge_error_command_unavailable",
        "error_api_unavailable": "bridge_error_api_unavailable",
        "error_unsafe_overlap": "bridge_error_unsafe_overlap",
        "error_not_connected": "apply_error_not_connected",
        "error_identity_mismatch": "apply_error_identity_mismatch",
        "error_catalog_not_ready": "apply_error_catalog_not_ready",
    }
    if status in keys:
        return tr(keys[status])
    text = str(message or "").strip()
    return text or tr("bridge_error_generic")


def _premiere_process_via_toolhelp() -> bool | None:
    if not IS_WINDOWS:
        return None

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * PROCESSENTRY32W_MAX_PATH),
        ]

    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        kernel32.Process32FirstW.restype = wintypes.BOOL
        kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        kernel32.Process32NextW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
        if snapshot == wintypes.HANDLE(-1).value:
            return None

        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)

        found = False
        has_entry = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        target_names = {name.lower() for name in PREMIERE_PROCESS_NAMES}

        while has_entry:
            if str(entry.szExeFile).lower() in target_names:
                found = True
                break
            has_entry = kernel32.Process32NextW(snapshot, ctypes.byref(entry))

        kernel32.CloseHandle(snapshot)
        return found
    except Exception as exc:
        app_log.log_exception("Premiere Toolhelp process check failed", exc)
        return None


def _premiere_process_via_tasklist() -> bool | None:
    if not IS_WINDOWS:
        return None

    try:
        startupinfo = None
        creationflags = 0
        if hasattr(subprocess, "STARTUPINFO"):
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            creationflags = subprocess.CREATE_NO_WINDOW

        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Adobe Premiere Pro.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
            startupinfo=startupinfo,
            creationflags=creationflags,
        )
    except Exception as exc:
        app_log.log_exception("Premiere tasklist process check failed", exc)
        return None

    if result.returncode != 0:
        return None

    output = (result.stdout or "").lower()
    for process_name in PREMIERE_PROCESS_NAMES:
        if process_name.lower() in output:
            return True

    return False


def _premiere_process_via_proc() -> bool | None:
    """Detect Adobe Premiere Pro.exe running under Neutron/Wine via /proc/<pid>/cmdline."""
    if IS_WINDOWS:
        return None
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return None
    targets = tuple(name.lower() for name in PREMIERE_PROCESS_NAMES)
    try:
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                raw = (entry / "cmdline").read_bytes()
            except OSError:
                continue
            if not raw:
                continue
            cmdline = raw.replace(b"\x00", b" ").decode("utf-8", errors="ignore").lower()
            if any(target in cmdline for target in targets):
                return True
    except OSError:
        return None
    return False


def premiere_process_is_running() -> bool | None:
    """Checks the Premiere process directly. Returns None if checks cannot run."""
    if not IS_WINDOWS:
        return _premiere_process_via_proc()
    toolhelp_running = _premiere_process_via_toolhelp()
    if toolhelp_running is not None:
        return toolhelp_running

    return _premiere_process_via_tasklist()


def _open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))


def premiere_is_running() -> bool:
    """Best-effort check that Premiere is running (used by Diagnostics)."""
    process_running = premiere_process_is_running()
    if process_running is not None:
        return process_running

    if not HAS_PYGETWINDOW:
        return True

    try:
        titles = gw.getAllTitles()
    except Exception:
        return True

    for title in titles:
        title_text = str(title or "")
        if "Adobe Premiere" in title_text or "Premiere Pro" in title_text:
            return True
    return False


def foreground_window_title_native() -> str | None:
    if not IS_WINDOWS or USER32 is None:
        return None
    try:
        hwnd = USER32.GetForegroundWindow()
        if not hwnd:
            return None
        length = USER32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buffer = ctypes.create_unicode_buffer(length + 1)
        USER32.GetWindowTextW(hwnd, buffer, length + 1)
        return buffer.value
    except Exception:
        return None


def foreground_window_handle_native() -> int | None:
    if not IS_WINDOWS or USER32 is None:
        return None
    try:
        hwnd = USER32.GetForegroundWindow()
        return int(hwnd) if hwnd else None
    except Exception:
        return None


def window_is_minimized_native(hwnd: int | None) -> bool:
    if not hwnd or USER32 is None:
        return False
    try:
        return bool(USER32.IsIconic(hwnd))
    except Exception:
        return False


class _NativeWindowCalls:
    """Adapts the module-level Win32 helpers to what PaletteWindowController expects."""

    def foreground_handle(self):
        return foreground_window_handle_native()

    def activate_handle(self, handle):
        activate_window_handle_native(handle)


def activate_window_handle_native(hwnd: int | None):
    if not hwnd or USER32 is None:
        return
    try:
        if window_is_minimized_native(hwnd):
            USER32.ShowWindow(hwnd, SW_RESTORE)
        USER32.BringWindowToTop(hwnd)
        USER32.SetForegroundWindow(hwnd)
        USER32.SetActiveWindow(hwnd)
        USER32.SetFocus(hwnd)
    except Exception:
        pass


def set_window_click_through_native(hwnd: int | None, enabled: bool) -> None:
    """Toggle WS_EX_TRANSPARENT: while set, mouse input passes through the whole window."""
    if not hwnd or USER32 is None:
        return
    gwl_exstyle, ws_ex_transparent = -20, 0x20
    try:
        style = USER32.GetWindowLongW(hwnd, gwl_exstyle)
        style = style | ws_ex_transparent if enabled else style & ~ws_ex_transparent
        USER32.SetWindowLongW(hwnd, gwl_exstyle, style)
    except Exception:
        pass


def premiere_is_focused() -> bool:
    """Whether the foreground window belongs to Premiere -- its floating panels and dialogs too.

    Decided by the process that owns the window. The title cannot say: a floating panel has an
    empty one, a dialog carries its own, and other programs can have "Adobe Premiere" in theirs.
    The title is only the fallback for when Windows will not name the process.
    """
    process_name = native_process_image_name(native_window_process_id(foreground_window_handle_native()))
    if process_name is not None:
        return is_premiere_process_name(process_name)
    title = foreground_window_title_native()
    if title is not None:
        return "Adobe Premiere" in title
    if not HAS_PYGETWINDOW:
        return False
    try:
        active = gw.getActiveWindow()
        if active is None:
            return False
        return "Adobe Premiere" in active.title
    except Exception:
        return False


_WATCHED_MUTATION_EVENTS = frozenset({"created", "modified", "moved", "deleted"})


class DataFilesChangeHandler(FileSystemEventHandler):
    def __init__(self, palette):
        self.palette = palette

    def on_any_event(self, event):
        if getattr(event, "is_directory", False):
            return
        if getattr(event, "event_type", "modified") not in _WATCHED_MUTATION_EVENTS:
            return
        for raw_path in (getattr(event, "src_path", ""), getattr(event, "dest_path", "")):
            if raw_path and Path(raw_path).name in WATCHED_DATA_FILES:
                self.palette.schedule_data_refresh()
                return


class PrfpsetFileChangeHandler(FileSystemEventHandler):
    def __init__(self, palette, target_filename: str):
        self.palette = palette
        self.target_filename = target_filename.casefold()

    def on_any_event(self, event):
        if getattr(event, "is_directory", False):
            return
        if getattr(event, "event_type", "modified") not in _WATCHED_MUTATION_EVENTS:
            return
        for raw_path in (getattr(event, "src_path", ""), getattr(event, "dest_path", "")):
            if raw_path and Path(raw_path).name.casefold() == self.target_filename:
                self.palette.schedule_prfpset_refresh()
                return


# Palette category chip -> item types it shows.
CATEGORY_TYPE_FILTERS = {
    "Video": {"video"},
    "Audio": {"audio"},
    "Transicoes": {"transition_video", "transition_audio"},
    "Presets": {"preset"},
    "Projeto": {"project_item"},
    "Favoritos": {"favorite_item"},
    "Novo": {"generic_item"},
}


PROJECT_VIDEO_EXTS = {
    ".mov", ".mp4", ".m4v", ".mkv", ".avi", ".mxf", ".webm", ".mts",
    ".m2ts", ".wmv", ".flv", ".r3d", ".braw", ".ts", ".mpg", ".mpeg",
}
PROJECT_AUDIO_EXTS = {
    ".wav", ".mp3", ".aac", ".flac", ".ogg", ".m4a", ".aif", ".aiff", ".wma", ".opus",
}
PROJECT_IMAGE_EXTS = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff",
    ".psd", ".ai", ".svg", ".heic", ".tga", ".exr", ".dpx",
}
PROJECT_MOTION_EXTS = {".mogrt", ".aep", ".aepx"}


def classify_project_item(effect: dict) -> tuple[str, str]:
    """Return (icon_kind, accent_color) for a Premiere project item."""
    if effect.get("isSequence"):
        return "sequence", "#4ADE80"
    probe = str(effect.get("mediaPath") or effect.get("name") or "")
    ext = Path(probe).suffix.lower()
    if ext in PROJECT_VIDEO_EXTS:
        return "project", "#60A5FA"
    if ext in PROJECT_AUDIO_EXTS:
        return "audio", "#2DD4BF"
    if ext in PROJECT_IMAGE_EXTS:
        return "image", "#C084FC"
    if ext in PROJECT_MOTION_EXTS:
        return "layers", "#F59E0B"
    return "project", "#94A3B8"


# Result-row presentation model, shared by every place that renders a palette row.
def build_result_row_model(effect: dict) -> ResultRowModel:
    item_type = effect.get("type", "video")
    is_favorite = item_type == "favorite_item"
    project_accent = None
    # icon_kind names the row icon ResultRow.qml draws: fx, audio, transition, preset,
    # project, favorite, layers or label.
    if item_type == "preset":
        type_label = tr("type_preset")
        icon_kind = "preset"
        subtitle = effect.get("category", "Presets")
    elif item_type in {"transition_video", "transition_audio"}:
        type_label = tr("type_transition")
        icon_kind = "transition"
        subtitle = effect.get("category", "Transicoes")
    elif item_type == "project_item":
        type_label = tr("type_project")
        icon_kind, project_accent = classify_project_item(effect)
        subtitle = effect.get("treePath") or effect.get("category", "Projeto")
    elif item_type == "label_color":
        type_label = tr("type_label")
        icon_kind = "label"
        subtitle = effect.get("labelColor", "")
    elif item_type == "label_group_action":
        type_label = tr("type_action")
        icon_kind = "label"
        subtitle = tr("label_select_group_desc")
    elif item_type == "timeline_action":
        type_label = tr("type_action")
        icon_kind = "layers"
        subtitle = effect.get("category", "Timeline")
    elif item_type == "combo":
        type_label = tr("type_combo")
        icon_kind = "layers"
        subtitle = effect.get("category", "Combo")
    elif item_type == "slash_command":
        type_label = tr("type_command")
        icon_kind = "layers"
        subtitle = effect.get("description", "")
    elif item_type == "generic_item":
        type_label = tr("type_generic_item")
        icon_kind = "layers"
        subtitle = effect.get("category", "Novo")
    elif is_favorite:
        type_label = tr("type_favorite")
        icon_kind = "favorite"
        subtitle = effect.get("sourceTreePath") or effect.get("category", "Favoritos")
    else:
        type_label = tr("type_effect")
        icon_kind = "audio" if item_type == "audio" else "fx"
        subtitle = effect.get("category", "Effects")
    # Internal category keys ("Favoritos", "Transicoes"...) are shown translated, also
    # inside a path ("Transicoes > Video"); real Premiere names pass through unchanged.
    if subtitle and item_type != "slash_command":
        subtitle = " > ".join(tr_category(part) for part in subtitle.split(" > "))
    idle_kind = effect.get("_idleKind")
    if idle_kind == "pinned":
        prefix = tr("idle_badge_pinned")
        subtitle = f"{prefix} · {subtitle}" if subtitle else prefix
    key = frecency.item_key(effect)
    is_pinned = bool(key and key in load_pinned_items())
    accent_color = (
        effect.get("labelColor") if item_type == "label_color"
        else project_accent if item_type == "project_item"
        else None
    )
    return ResultRowModel(
        payload=effect,
        title=effect.get("name", ""),
        subtitle=subtitle,
        type_label=type_label,
        icon_kind=icon_kind,
        is_favorite=is_favorite,
        accent_kind=filter_key_for_item_type(item_type),
        accent_color=accent_color,
        is_pinned=is_pinned,
    )


class QtRootAdapter(QtCore.QObject):
    _schedule_requested = QtCore.Signal(int, int)
    _post_requested = QtCore.Signal(object)

    def __init__(self, app: QtWidgets.QApplication):
        super().__init__()
        self.app = app
        self._next_job_id = 1
        self._callbacks: dict[int, Callable] = {}
        self._timers: dict[int, QtCore.QTimer] = {}
        self._destroyed = False
        self._schedule_requested.connect(self._start_timer, QtCore.Qt.ConnectionType.QueuedConnection)
        self._post_requested.connect(self._run_post, QtCore.Qt.ConnectionType.QueuedConnection)

    def after(self, delay_ms: int, callback=None, *args):
        if callback is None:
            return None
        job_id = self._next_job_id
        self._next_job_id += 1
        self._callbacks[job_id] = lambda: callback(*args)
        self._schedule_requested.emit(max(0, int(delay_ms)), job_id)
        return job_id

    def post(self, callback=None, *args):
        if callback is None or self._destroyed:
            return
        self._post_requested.emit(lambda: callback(*args))

    def after_cancel(self, job_id):
        if job_id is None:
            return
        self._callbacks.pop(job_id, None)
        timer = self._timers.pop(job_id, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    @QtCore.Slot(int, int)
    def _start_timer(self, delay_ms: int, job_id: int):
        if job_id not in self._callbacks or self._destroyed:
            return
        timer = QtCore.QTimer(self)
        timer.setSingleShot(True)

        def fire():
            self._timers.pop(job_id, None)
            callback = self._callbacks.pop(job_id, None)
            timer.deleteLater()
            if callback is not None and not self._destroyed:
                callback()

        timer.timeout.connect(fire)
        self._timers[job_id] = timer
        timer.start(delay_ms)

    @QtCore.Slot(object)
    def _run_post(self, callback):
        if not self._destroyed:
            callback()

    def winfo_exists(self):
        return not self._destroyed

    def update(self):
        self.app.processEvents()

    def mainloop(self):
        return self.app.exec()

    def destroy(self):
        self._destroyed = True
        for job_id in list(self._callbacks):
            self.after_cancel(job_id)
        self.app.quit()



class AppQueryServices:
    """Binds the module-level query helpers and the loader into one injectable object.

    Exists so PaletteViewModel can be unit-tested against a fake instead of the whole app.
    """

    def __init__(self, loader):
        self.loader = loader

    def resolve_alias(self, raw_query: str) -> str:
        return resolve_alias_query(raw_query)

    def parse_label_command(self, query: str):
        return parse_label_command(query)

    def build_label_color_items(self, label_filter: str):
        return list(build_label_color_items(label_filter))

    def parse_slash_command(self, query: str):
        return parse_slash_command(query)

    def build_slash_command_hints(self, raw_query: str) -> list[dict]:
        return build_slash_command_hints(raw_query)

    def parse_parametric_command(self, query: str) -> dict | None:
        return parse_parametric_command(query)

    def build_idle_items(self, type_filters=None) -> list[dict]:
        catalog = [item.payload for item in self.loader.snapshot.indexed_items]
        return frecency.build_idle_items(
            catalog,
            pins=load_pinned_items(),
            usage=load_usage_stats(),
            type_filters=type_filters,
        )

    def toggle_pin(self, payload: dict) -> bool:
        return toggle_pinned_item(payload)

    def search(self, query: str, type_filters=None):
        return self.loader.search(query, type_filters=type_filters)

    def build_row_model(self, payload: dict) -> ResultRowModel:
        return build_result_row_model(payload)

    def category_type_filters(self, category: str):
        return CATEGORY_TYPE_FILTERS.get(category)

    def translate(self, key: str, **kwargs) -> str:
        return tr(key, **kwargs)


class AppSettingsServices:
    """The app window's view-models reach settings and the running app only through this."""

    def __init__(self, palette):
        self.palette = palette

    def current_language(self) -> str:
        return CURRENT_LANGUAGE

    def set_language(self, code: str) -> None:
        set_language(code)
        self.palette.on_language_changed()
        tray = getattr(self.palette, "tray", None)
        if tray is not None:
            tray.refresh_menu()

    def load_preferences(self) -> dict:
        return load_app_preferences()

    def ui_density(self) -> str:
        return load_ui_density()

    def set_ui_density(self, density: str) -> None:
        clean = save_ui_density(density)
        self.palette.ui_density = clean
        self.palette.qml_host.set_ui_density(clean)

    def save_preferences(
        self,
        *,
        animations: bool,
        reconstruct_easing: bool,
        native_preset_apply: bool | None = None,
    ) -> None:
        save_app_preferences(
            animations=animations,
            reconstruct_easing=reconstruct_easing,
            native_preset_apply=native_preset_apply,
        )
        self.palette.animations_enabled = animations
        self.palette.reconstruct_easing_enabled = reconstruct_easing
        if native_preset_apply is not None:
            self.palette.native_preset_apply_enabled = bool(native_preset_apply)
        self.palette.qml_host.set_animations_enabled(animations)

    def startup_enabled(self) -> bool:
        return startup_registry_enabled()

    def set_startup_enabled(self, enabled: bool) -> bool:
        return set_startup_registry_enabled(enabled)

    def load_core_shortcuts(self) -> dict:
        return load_core_shortcuts()

    def save_core_shortcuts(self, *, palette_shortcut: str, quit_shortcut: str) -> tuple[bool, bool]:
        save_core_shortcuts(palette_shortcut=palette_shortcut, quit_shortcut=quit_shortcut)
        listener = getattr(self.palette, "hotkey_listener", None)
        refused = (False, False)
        if listener is not None:
            listener.reload()
            if hasattr(listener, "core_shortcut_failures"):
                refused = listener.core_shortcut_failures()
        shortcuts_vm = getattr(self.palette, "shortcuts_settings", None)
        if shortcuts_vm is not None:
            shortcuts_vm.refresh()
        return refused

    def favorites_count(self) -> int:
        return int(self.palette.loader.favorite_item_count)

    def template_project_path(self) -> str:
        path = find_template_project_file(self.palette)
        return str(path) if path is not None else ""

    def open_template_project(self) -> bool:
        path = find_template_project_file(self.palette)
        if path is None:
            return False
        if IS_WINDOWS and hasattr(os, "startfile"):
            try:
                os.startfile(str(path))
                return True
            except OSError:
                return False
        return QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))

    def open_template_folder(self) -> bool:
        path = find_template_project_file(self.palette)
        if path is None:
            return False
        if IS_WINDOWS:
            try:
                subprocess.Popen(["explorer", f"/select,{path}"])
                return True
            except OSError:
                pass
        _open_folder(path.parent)
        return True

    def custom_favorites(self) -> list[dict]:
        return load_custom_favorites(self.palette.loader.paths.custom_favorites_file)

    def pick_and_add_custom_favorites(self) -> list[dict]:
        path = self.palette.loader.paths.custom_favorites_file
        # app_window is a QQuickWindow, not a QWidget: passing it to QFileDialog raises TypeError.
        files, _selected = QtWidgets.QFileDialog.getOpenFileNames(
            None,
            tr("settings_favorites_dialog_title"),
            str(Path.home()),
            "Media (*.mp4 *.mov *.mkv *.avi *.mp3 *.wav *.aac *.png *.jpg *.jpeg *.webp *.svg *.psd *.mogrt);;All files (*.*)",
        )
        app_window = getattr(self.palette, "app_window", None)
        if app_window is not None:
            app_window.raise_()
            app_window.requestActivate()
        existing = load_custom_favorites(path)
        if not files:
            return existing
        added = list(existing)
        for raw_file in files:
            p = Path(raw_file)
            added.append({"name": p.stem or p.name, "mediaPath": str(p)})
        save_custom_favorites(added, path)
        self.palette.loader.request_refresh(self.palette.root, self.palette._on_loader_snapshot_ready, force=True)
        return load_custom_favorites(path)

    def remove_custom_favorite(self, media_path: str) -> list[dict]:
        path = self.palette.loader.paths.custom_favorites_file
        target = os.path.normcase(os.path.normpath(str(media_path or "").strip()))
        remaining = [
            entry for entry in load_custom_favorites(path)
            if os.path.normcase(os.path.normpath(entry["mediaPath"])) != target
        ]
        save_custom_favorites(remaining, path)
        self.palette.loader.request_refresh(self.palette.root, self.palette._on_loader_snapshot_ready, force=True)
        return load_custom_favorites(path)

    def premiere_labels(self) -> list[dict]:
        return list(load_premiere_label_preferences())

    def alias_entries(self) -> list[dict]:
        return load_alias_entries()

    def catalog_items(self) -> list[dict]:
        return list(self.palette.loader.snapshot.all_items)

    def hotkey_entries(self) -> list[dict]:
        return load_custom_hotkey_entries()

    def save_hotkey_entries(self, entries: list[dict]) -> None:
        save_custom_hotkey_entries(entries)

    def reload_hotkeys(self) -> tuple[int, ...]:
        listener = getattr(self.palette, "hotkey_listener", None)
        if listener is None:
            return ()
        listener.reload()
        return listener.failed_custom_entry_indexes()

    def premiere_shortcut_conflicts(self) -> dict:
        """Premiere's shortcuts by combination, named as Premiere names them (not cmd.* IDs)."""
        names = premiere_names.command_names(CURRENT_LANGUAGE)
        return {combination: tuple(dict.fromkeys(names.name(command) for command in commands))
                for combination, commands in load_premiere_shortcut_conflicts().items()}

    def parse_shortcut(self, text: str):
        return parse_hotkey_shortcut(text)

    def normalize(self, text: str) -> str:
        return normalize_search_text(text)

    def save_alias_entries(self, entries: list[dict]) -> None:
        save_alias_entries(entries)

    def alias_target_exists(self, target: str, entries: list[dict]) -> bool:
        return bool(resolve_action_query_items(self.palette.loader, target, limit=1, alias_entries=entries))

    def alias_targets(self) -> list[dict]:
        return build_alias_target_catalog(self.palette.loader)

    def diagnostics(self) -> list[dict]:
        return collect_diagnostics(self.palette)

    def run_diagnostic_action(self, action: str) -> str:
        if action == "refresh_catalog":
            self.palette.loader.request_refresh(self.palette.root, self.palette._on_loader_snapshot_ready, force=True)
        elif action == "open_shortcut_folder":
            _open_folder(Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents" / "Adobe" / "Premiere Pro")
        elif action == "open_data_folder":
            _open_folder(DATA_DIR)
        elif action == "import_preset_catalog":
            adapter = self.palette.execution_adapter
            if not hasattr(adapter, "import_prfpset_catalog"):
                return tr("diag_import_failed")
            # Paint the row's "waiting" note before the plugin's file picker blocks this thread.
            self.palette.app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            return tr("diag_import_done") if adapter.import_prfpset_catalog() is not None else tr("diag_import_failed")
        elif action == "configure_premiere_bindings":
            kys_file = find_premiere_kys_file()
            if kys_file is None:
                return tr("diag_bindings_no_profile")
            if premiere_is_running():
                self.palette.schedule_configure_premiere_bindings()
                return tr("diag_bindings_waiting_close")
            try:
                result = premiere_kys.configure_kys_file(kys_file)
            except Exception as exc:
                app_log.log_exception("Premiere .kys configuration failed", exc)
                return tr("diag_bindings_failed", error=str(exc))
            invalidate_label_preferences_cache()
            added = int(result.get("added", 0))
            if added > 0:
                return tr("diag_bindings_configured", added=added, profile=kys_file.name)
            return tr("diag_bindings_already_ok")
        return ""

    def reload_catalogs(self) -> bool:
        refresh = getattr(self.palette.execution_adapter, "refresh_catalogs", None)
        connected = bool(refresh()) if callable(refresh) else False
        self.palette.loader.request_refresh(self.palette.root, self.palette._on_loader_snapshot_ready, force=True)
        return connected

    def app_version(self) -> str:
        return APP_VERSION

    def log_path(self) -> str:
        return str(app_log.LOG_FILE) if app_log.LOG_FILE else ""

    def open_log(self) -> None:
        log_file = app_log.LOG_FILE
        if log_file is None:
            return
        log_file.parent.mkdir(parents=True, exist_ok=True)
        target = log_file if log_file.exists() else log_file.parent
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(target)))

    def translate(self, key: str, **kwargs) -> str:
        return tr(key, **kwargs)

    # --- Nest config --------------------------------------------------------------------

    def load_nest_preferences(self) -> dict[str, str]:
        return load_nest_preferences()

    def save_nest_preferences(self, *, nest_bin: str, nest_prefix: str) -> None:
        save_nest_preferences(nest_bin=nest_bin, nest_prefix=nest_prefix)

    # --- Settings backup (Export / Import JSON) -----------------------------------------

    def export_settings_dialog(self) -> tuple[bool, str]:
        path_str, _ = QtWidgets.QFileDialog.getSaveFileName(
            None,
            tr("settings_export"),
            str(Path.home() / "fxpalette-settings.json"),
            "JSON (*.json);;All files (*.*)",
        )
        if not path_str:
            return False, ""
        try:
            settings_io.export_settings_bundle(
                Path(path_str),
                settings_data=_load_settings_data(),
                custom_favorites=load_custom_favorites(),
            )
            return True, tr("settings_exported_ok", path=Path(path_str).name)
        except Exception as exc:
            app_log.log_exception("Settings export failed", exc)
            return False, tr("settings_backup_failed", error=str(exc))

    def import_settings_dialog(self) -> tuple[bool, str]:
        path_str, _ = QtWidgets.QFileDialog.getOpenFileName(
            None,
            tr("settings_import"),
            str(Path.home()),
            "JSON (*.json);;All files (*.*)",
        )
        if not path_str:
            return False, ""
        try:
            imported_settings, imported_favorites = settings_io.parse_settings_bundle(Path(path_str))
            settings_io.backup_file_before_import(SETTINGS_FILE)
            merged = _load_settings_data()
            merged.update(imported_settings)
            _save_settings_data(merged)
            if imported_favorites:
                save_custom_favorites(imported_favorites)
            if "language" in imported_settings:
                apply_language(imported_settings["language"])
                self.palette.on_language_changed()
            listener = getattr(self.palette, "hotkey_listener", None)
            if listener is not None:
                listener.reload()
            self.palette.loader.request_refresh(
                self.palette.root, self.palette._on_loader_snapshot_ready, force=True
            )
            if getattr(self.palette, "combos_settings", None) is not None:
                self.palette.combos_settings.refresh()
            return True, tr("settings_imported_ok")
        except Exception as exc:
            app_log.log_exception("Settings import failed", exc)
            return False, tr("settings_backup_failed", error=str(exc))

    # --- Combos -------------------------------------------------------------------------

    def combo_entries(self) -> list[dict]:
        return load_combo_entries()

    def save_combo_entries(self, entries: list[dict]) -> None:
        save_combo_entries(entries)
        self.palette.loader.request_refresh(
            self.palette.root, self.palette._on_loader_snapshot_ready, force=True
        )

    def combo_step_targets(self) -> list[dict]:
        kind_by_type = {
            "video": "video_effects",
            "audio": "audio_effects",
            "transition_video": "transitions",
            "preset": "presets",
            "generic_item": "favorites",
            "favorite_item": "favorites",
            "timeline_action": "actions",
            "label_color": "labels",
            "label_group_action": "labels",
        }
        targets: list[dict] = []
        for label in load_premiere_label_preferences():
            targets.append({
                "name": str(label["name"]),
                "category": "Labels",
                "kind": "labels",
                "payload": dict(label),
            })
        for item in self.palette.loader.snapshot.all_items:
            item_type = str(item.get("type") or "")
            if item_type in {"combo", "project_item", "slash_command"}:
                continue
            if item_type == "timeline_action" and item.get("action") == "nest":
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            targets.append({
                "name": name,
                "category": str(item.get("category") or item_type),
                "kind": kind_by_type.get(item_type, "actions"),
                "payload": dict(item),
            })
        targets.sort(key=lambda t: (normalize_search_text(t["category"]), normalize_search_text(t["name"])))
        return targets

    # --- .kys Assistant -----------------------------------------------------------------

    def kys_assistant_state(self) -> dict:
        kys_file = find_premiere_kys_file()
        label_names = [str(item.get("name") or "") for item in load_premiere_label_preferences()]
        commands = premiere_kys.inspect_kys_profile(kys_file, label_names=label_names)
        backups = premiere_kys.list_kys_backups(kys_file)
        return {
            "profilePath": str(kys_file) if kys_file is not None else "",
            "commands": commands,
            "backups": backups,
        }

    def restore_kys_backup(self, backup_path: str) -> str:
        kys_file = find_premiere_kys_file()
        if kys_file is None:
            return tr("diag_bindings_no_profile")
        if premiere_is_running():
            return tr("kys_restore_premiere_open")
        try:
            premiere_kys.restore_kys_backup(kys_file, Path(backup_path))
            invalidate_label_preferences_cache()
            return tr("kys_restore_ok")
        except Exception as exc:
            app_log.log_exception("Premiere .kys restore failed", exc)
            return tr("kys_restore_failed", error=str(exc))


class QtEffectPalette:
    CATEGORY_TYPE_FILTERS = CATEGORY_TYPE_FILTERS

    def __init__(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
        self.app.setQuitOnLastWindowClosed(False)
        if APP_ICON_PNG.exists():
            self.app.setWindowIcon(QtGui.QIcon(str(APP_ICON_PNG)))
        self.root = QtRootAdapter(self.app)
        self.loader = EffectsLoader()
        self.view_model = PaletteViewModel(AppQueryServices(self.loader))
        self.execution_adapter = create_execution_adapter()
        # QML binds straight to applyState.busy / applyState.state, so no widget
        # projection slot is needed any more.
        self.apply_controller = ApplyController(self.execution_adapter, self.root)
        prefs = load_app_preferences()
        self.animations_enabled = prefs["animations"]
        self.reconstruct_easing_enabled = prefs["reconstructEasing"]
        self.native_preset_apply_enabled = prefs["nativePresetApply"]
        self.ui_density = load_ui_density()
        self.native_preset_applicator = NativePresetApplicator() if NativePresetApplicator is not None else None
        if self.native_preset_apply_enabled and warmup_preset_cache is not None and not os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            warmup_preset_cache()
        if not IS_WINDOWS and not os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            neutron_win32.warmup_helper()
        self.is_open = False
        self._search_job = None
        self._data_refresh_job = None
        self._prfpset_refresh_job = None
        self._watch_job = None
        self._data_observer = None
        self.window_controller = None  # built in _build(), once the window exists
        self._apply_poll_job = None
        self._apply_close_job = None
        self._bindings_wait_job = None
        self._apply_started_at = None
        self._partial_notice = ""  # what a preset left out, said through the tray once the palette closes
        self._pending_nest_effect = None
        self._combo_queue: list[dict] = []
        self._combo_name = ""
        self._combo_total = 0
        self._exiting = False
        self.app_window = None
        self._app_window_chrome = None
        self.tray = None
        self._build()
        self._settings_services = AppSettingsServices(self)
        self.general_settings = GeneralSettingsViewModel(self._settings_services)
        # Built on the window's first open: it reads every catalog and Premiere's keyboard profile.
        self.shortcuts_settings = None
        self.aliases_settings = None
        self.combos_settings = None
        self.diagnostics_settings = None
        self._start_file_watcher()

    def _build(self):
        self._load_qt_fonts()
        self.ui_font_family = self._choose_qt_font_family()

        self.qml_host = QmlPaletteHost(
            self.view_model,
            self.apply_controller,
            tr,
            category_label=tr_category,
            animations_enabled=self.animations_enabled,
            ui_density=self.ui_density,
        )
        self.qml_host.load()
        self.window = self.qml_host.window

        self.window.applyRequested.connect(self._apply_selected)
        self.window.applyWithPlacementRequested.connect(self._apply_selected_with_placement)
        self.window.quickApplyIndexRequested.connect(self._apply_at_index)
        self.window.dismissed.connect(self.hide)
        self.window.refreshRequested.connect(self._manual_refresh)
        self.window.nestConfirmed.connect(self._confirm_nest_options)
        self.window.nestCancelled.connect(self._cancel_nest_options)
        self.window.closeFinished.connect(self._on_close_finished)

        window_adapter = QuickWindowAdapter(self.window)
        self.window_controller = PaletteWindowController(
            window_adapter,
            self.root,
            _NativeWindowCalls(),
            on_focus_acquired=self._report_focus_acquired,
        )
        # QCursor.pos() and the window position are both in Qt's logical coordinates.
        self.margin_pass_through = ShadowMarginPassThrough(
            shell_rect=window_adapter.shell_rect,
            cursor_pos=lambda: (QtGui.QCursor.pos().x(), QtGui.QCursor.pos().y()),
            handle=window_adapter.handle,
            set_click_through=set_window_click_through_native,
            scheduler=self.root,
        )

        self.view_model.set_connection_state(self.loader.snapshot.connection_state)

    def _load_qt_fonts(self):
        for font_path in (GOOGLE_SANS_FLEX_REGULAR, GOOGLE_SANS_FLEX_MEDIUM, CAL_SANS_REGULAR):
            if font_path.exists():
                QtGui.QFontDatabase.addApplicationFont(str(font_path))

    def _choose_qt_font_family(self) -> str:
        families = set(QtGui.QFontDatabase.families())
        if "Google Sans Flex" in families:
            return "Google Sans Flex"
        if IS_WINDOWS:
            return "Segoe UI"
        return "Noto Sans" if "Noto Sans" in families else ""

    def _refresh_list(self):
        self._search_job = None
        self.view_model.set_query(self.window.property("searchText") or "")

    def _move_selection(self, direction: int):
        self.view_model.move_selection(direction)

    def _selected_payload(self):
        return self.view_model.selected_payload()

    def _apply_action_label(self, effect: dict) -> str:
        effect_type = effect.get("type")
        if effect_type in {"project_item", "generic_item", "favorite_item"}:
            return tr("action_inserting")
        if effect_type in {"transition_video", "transition_audio"}:
            return tr("action_applying_transition")
        if effect_type == "preset":
            return tr("action_applying_preset")
        if effect_type == "timeline_action":
            return tr("action_executing")
        return tr("action_applying")

    def _set_apply_busy(self, busy: bool, label: str = ""):
        if not busy:
            self.apply_controller.reset()
        if label:
            self.view_model.set_status_override(label)

    def _complete_apply(self, status: str):
        self._apply_poll_job = None
        effect = self.apply_controller.activeEffect
        effect_name = effect.get("name", "") if effect else ""

        self.apply_controller.complete(status)

        if self.apply_controller.state == "success":
            record_item_usage(effect)
            if self._combo_queue:
                self._advance_combo_queue()
                return
            skipped = self._skipped_preset_parameters()
            cut = self._animation_cut_at_clip_end()
            suffix = ""
            if effect and effect.get("type") == "transition_video":
                placement = str(effect.get("transitionPlacement") or "").upper()
                if placement == "END":
                    suffix = f" ({tr('transition_pos_end')})"
                elif placement == "BOTH":
                    suffix = f" ({tr('transition_pos_both')})"
            if skipped or cut:
                partial = tr("status_applied_partial", name=effect_name, skipped=skipped) if skipped \
                    else tr("status_applied_cut", name=effect_name)
                if skipped and cut:
                    partial += " · " + tr("status_cut_note")
                self.view_model.set_status_override(partial)
                if self.is_open:
                    # The palette closes now like after any apply -- it used to be held open for
                    # seconds to be read, with the keys going to its search field -- and what was
                    # left out is said through the tray once it is gone.
                    self._partial_notice = partial
                else:
                    self._notify_if_closed(partial)
            else:
                self.view_model.set_status_override(tr("status_applied", name=effect_name) + suffix)
            self._apply_close_job = self.root.after(APPLY_SUCCESS_CLOSE_DELAY_MS, self._finish_successful_apply)
            return

        reader = getattr(self.execution_adapter, "last_error_message", None)
        message = reader(self.apply_controller.command_timestamp) if callable(reader) else None
        self._combo_queue.clear()
        self._combo_name = ""
        self._combo_total = 0
        failure = format_apply_failure(status, message)
        self.view_model.set_status_override(failure)
        self._notify_if_closed(f"{effect_name}: {failure}" if effect_name else failure)
        self.window.focusSearch()

    def _notify_if_closed(self, text: str) -> None:
        """A shortcut applies with the palette closed, so its status strip is unseen: say it
        through the tray instead. With the palette open the strip already shows it."""
        if self.is_open or not text:
            return
        tray = getattr(self, "tray", None)
        if tray is not None:
            tray.notify(text)

    def _animation_cut_at_clip_end(self) -> bool:
        """True when the clip was shorter than the preset's animation, so only the part that fits was applied."""
        reader = getattr(self.execution_adapter, "last_response_data", None)
        data = reader(self.apply_controller.command_timestamp) if callable(reader) else None
        return bool((data or {}).get("animationCutAtClipEnd"))

    def _skipped_preset_parameters(self) -> str:
        """The settings a preset could not reproduce (Premiere gives plugins no way to write them),
        grouped by effect; empty when everything was applied. A few named ones are listed by name
        ("Curve Graph (Impact Wiggle)"); anything else is a count ("Lumetri Color (24)"), since
        most of them come with no name and a list of "#4, #5, #32..." says nothing."""
        reader = getattr(self.execution_adapter, "last_response_data", None)
        data = reader(self.apply_controller.command_timestamp) if callable(reader) else None
        by_effect: dict[str, list] = {}
        for entry in (data or {}).get("skippedParameters") or []:
            if isinstance(entry, dict):
                effect = str(entry.get("effect") or entry.get("matchName") or "?")
                by_effect.setdefault(effect, []).append(entry)
        labels = []
        for effect, entries in by_effect.items():
            names = list(dict.fromkeys(str(entry.get("name")) for entry in entries if entry.get("name")))
            if names and len(names) == len(dict.fromkeys(entry.get("index") for entry in entries)) <= 2:
                labels.extend(f"{name} ({effect})" for name in names)
            else:
                labels.append(f"{effect} ({len(entries)})")
        return ", ".join(labels)

    def _finish_successful_apply(self):
        self._apply_close_job = None
        self._set_apply_busy(False)
        self.hide()
        notice, self._partial_notice = self._partial_notice, ""
        self._notify_if_closed(notice)

    def _poll_apply_status(self):
        self._apply_poll_job = None
        if not self.apply_controller.busy:
            return
        status = self.execution_adapter.poll_status(self.apply_controller.command_timestamp)
        if status and status != self.apply_controller.lastStatus:
            self.apply_controller.set_last_status(status)
        if status and self.execution_adapter.is_terminal(status):
            self._complete_apply(status)
            return
        if self._apply_started_at is not None:
            elapsed_ms = (time.perf_counter() - self._apply_started_at) * 1000.0
            if elapsed_ms >= apply_status_timeout_ms(self.apply_controller.activeEffect):
                # reset() re-enables the widgets through _on_apply_state_changed.
                name = (self.apply_controller.activeEffect or {}).get("name", "")
                self.apply_controller.reset()
                self.view_model.set_status_override(tr("status_no_response"))
                self._notify_if_closed(f"{name}: {tr('status_no_response')}" if name else tr("status_no_response"))
                self.window.focusSearch()
                return
        self._apply_poll_job = self.root.after(APPLY_STATUS_POLL_MS, self._poll_apply_status)

    def _begin_apply(self, effect: dict):
        action = self._apply_action_label(effect)
        name = effect.get("name", "")
        suffix = ""
        if effect.get("type") == "transition_video":
            placement = str(effect.get("transitionPlacement") or "").upper()
            if placement == "END":
                suffix = f" ({tr('transition_pos_end')})"
            elif placement == "BOTH":
                suffix = f" ({tr('transition_pos_both')})"
        self.apply_controller.begin(effect)
        self._set_apply_busy(True, f"{action}: {name}{suffix}")
        self.app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        if effect.get("type") in {"project_item", "generic_item", "favorite_item"}:
            self._begin_apply_with_track_check(effect)
            return
        if effect.get("type") == "preset" and self._can_apply_preset_natively():
            if IS_WINDOWS:
                self._begin_native_preset_apply(effect)
            else:
                self._begin_neutron_native_preset_apply(effect)
            return
        self._dispatch_apply(effect)

    def _can_apply_preset_natively(self) -> bool:
        if not getattr(self, "native_preset_apply_enabled", True):
            return False
        if not IS_WINDOWS:
            return neutron_env.find_neutron_prefix() is not None
        return bool(
            getattr(self, "native_preset_applicator", None) is not None
            and self.window_controller is not None
            and self.window_controller.previous_handle
        )

    def _begin_neutron_native_preset_apply(self, effect: dict) -> None:
        """Apply a preset natively on Linux+Neutron via OleSetClipboard XML + Paste Attributes."""
        import native_preset_apply as npa

        preset_name = str(effect.get("name") or "").strip()
        preset_category = str(effect.get("category") or "").strip()
        adapter = getattr(self, "execution_adapter", None)
        preferred_version = getattr(adapter, "host_version", None) if adapter is not None else None

        selected_count = None
        target_duration_ticks = None
        if adapter is not None and hasattr(adapter, "selected_clip_info"):
            try:
                selected_count, target_duration_ticks = adapter.selected_clip_info(timeout_ms=700)
            except Exception:
                selected_count = None
                target_duration_ticks = None

        if selected_count == 0:
            self._set_apply_busy(False)
            msg = tr("status_no_selected_clips")
            self.view_model.set_status_override(msg)
            self._notify_if_closed(f"{preset_name}: {msg}" if preset_name else msg)
            return

        if self.is_open:
            self.hide()
            try:
                self.window.hide()
                self.app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            except Exception:
                pass

        shortcut, _ = find_premiere_command_shortcut("cmd.edit.pasteattributes")
        if shortcut is None:
            shortcut = PremiereCommandShortcut(vk=0x56, ctrl=True, alt=True)

        def worker() -> None:
            ok = False
            try:
                idx = npa.get_prfpset_index(preferred_version=preferred_version)
                entry = idx.lookup(preset_name, preset_category) if idx is not None else None
                synth = (
                    npa.synthesize_trackitem_xml(
                        idx.by_id,
                        entry.filter_preset_ids,
                        entry.name,
                        entry.category,
                        target_duration_ticks=target_duration_ticks,
                        match_clip_duration=True,
                    )
                    if (idx is not None and entry is not None)
                    else None
                )
                if synth is not None:
                    xml_payloads = [p for p in (synth.xml_text, synth.audio_xml_text) if p]
                    ok = True
                    for xml_text in xml_payloads:
                        res = neutron_win32.paste_attributes_xml(
                            xml_text.encode("utf-8"),
                            vk=shortcut.vk,
                            ctrl=bool(shortcut.ctrl),
                            alt=bool(shortcut.alt),
                            shift=bool(shortcut.shift),
                            wait_dialog_ms=2500,
                            auto_enter=True,
                        )
                        if not res.get("ok"):
                            print(f"[NativePreset/Neutron] {preset_name}: {res}", flush=True)
                            ok = False
                            break
            except Exception as exc:
                print(f"[NativePreset/Neutron] EXCEPTION: {exc!r}", flush=True)
                app_log.log_exception("Neutron native preset apply failed", exc)
                ok = False

            def finish():
                if ok:
                    record_item_usage(effect)
                    if self._combo_queue:
                        self._advance_combo_queue()
                        return
                    self._set_apply_busy(False)
                    done_msg = tr("status_applied", name=preset_name)
                    self.view_model.set_status_override(done_msg)
                    self._notify_if_closed(done_msg)
                    return
                # Seamless fallback to UXP preset reconstruction.
                self._dispatch_apply(effect)

            self.root.post(finish)

        if IS_WINDOWS:
            threading.Thread(target=worker, daemon=True).start()
        else:
            self.root.after(CLOSE_ANIMATION_MS + 20, lambda: threading.Thread(target=worker, daemon=True).start())

    def _begin_native_preset_apply(self, effect: dict) -> None:
        """Apply a preset natively via Premiere's Paste Attributes clipboard XML; fall back to UXP."""
        premiere_hwnd = self.window_controller.previous_handle
        applicator = self.native_preset_applicator
        preset_name = str(effect.get("name") or "").strip()
        preset_category = str(effect.get("category") or "").strip()
        adapter = getattr(self, "execution_adapter", None)
        preferred_version = getattr(adapter, "host_version", None) if adapter is not None else None

        # Query selection count & first clip duration on the Qt main thread (QWebSocket lives there).
        selected_count = None
        target_duration_ticks = None
        if adapter is not None:
            if hasattr(adapter, "selected_clip_info"):
                try:
                    selected_count, target_duration_ticks = adapter.selected_clip_info(timeout_ms=700)
                except Exception:
                    selected_count = None
                    target_duration_ticks = None
            elif hasattr(adapter, "selected_clip_count"):
                try:
                    selected_count = adapter.selected_clip_count(timeout_ms=700)
                except Exception:
                    selected_count = None

        if selected_count == 0:
            self._set_apply_busy(False)
            msg = tr("status_no_selected_clips")
            self.view_model.set_status_override(msg)
            self._notify_if_closed(f"{preset_name}: {msg}" if preset_name else msg)
            return

        # Hide the palette immediately so Paste Attributes dialog appears cleanly on top of Premiere.
        if self.is_open:
            self.hide()
            try:
                self.window.hide()
                self.app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            except Exception:
                pass

        def open_paste_attributes() -> bool:
            shortcut, _ = find_premiere_command_shortcut("cmd.edit.pasteattributes")
            if shortcut is not None:
                return send_native_shortcut(shortcut)
            # Default Premiere Pro shortcut for Edit > Paste Attributes is Ctrl+Alt+V.
            return send_native_shortcut(PremiereCommandShortcut(vk=0x56, ctrl=True, alt=True))

        def focus_timeline_panel() -> bool:
            shortcut, _ = find_premiere_command_shortcut("cmd.window.timelines")
            if shortcut is not None:
                return send_native_shortcut(shortcut)
            # Default Premiere Pro shortcut for Window > Timelines is Shift+3.
            return send_native_shortcut(PremiereCommandShortcut(vk=0x33, shift=True))

        def worker() -> None:
            try:
                result = applicator.apply_preset(
                    premiere_hwnd=premiere_hwnd,
                    preset_name=preset_name,
                    preset_category=preset_category,
                    selected_clip_count=selected_count,
                    preferred_version=preferred_version,
                    paste_attributes_shortcut=open_paste_attributes,
                    focus_timeline_shortcut=focus_timeline_panel,
                    target_duration_ticks=target_duration_ticks,
                )
            except Exception as exc:
                print(f"[NativePreset] EXCEPTION: {exc!r}")
                app_log.log_exception("Native preset apply failed", exc)
                result = None

            def finish():
                if result is not None and result.ok:
                    record_item_usage(effect)
                    if self._combo_queue:
                        self._advance_combo_queue()
                        return
                    self._set_apply_busy(False)
                    done_msg = tr("status_applied", name=preset_name)
                    self.view_model.set_status_override(done_msg)
                    self._notify_if_closed(done_msg)
                    return
                if result is None or result.fallback_recommended:
                    # Seamless fallback to UXP preset reconstruction.
                    self._dispatch_apply(effect)
                    return
                self._set_apply_busy(False)
                err_msg = tr("status_send_failed")
                self.view_model.set_status_override(err_msg)
                self._notify_if_closed(f"{preset_name}: {err_msg}" if preset_name else err_msg)

            self.root.post(finish)

        if IS_WINDOWS:
            threading.Thread(target=worker, daemon=True).start()
        else:
            self.root.after(CLOSE_ANIMATION_MS + 20, lambda: threading.Thread(target=worker, daemon=True).start())

    def _begin_apply_with_track_check(self, effect: dict):
        """Pre-flight a free Timeline track; drive Premiere's own "Add Tracks..." dialog first if needed."""
        adapter = getattr(self, "execution_adapter", None)
        if adapter is None or not hasattr(adapter, "check_track_availability"):
            self._dispatch_apply(effect)
            return
        generic_key = str(effect.get("genericKey") or "")
        tree_path = str(effect.get("treePath") or "")
        favorite_name = str(effect.get("name") or "") if effect.get("type") == "favorite_item" else ""
        if tree_path or favorite_name:
            check_timestamp = adapter.check_track_availability(generic_key, tree_path, favorite_name)
        else:
            check_timestamp = adapter.check_track_availability(generic_key)
        deadline = time.monotonic() + 2.0

        def poll():
            status = adapter.poll_status(check_timestamp)
            if status is None:
                if time.monotonic() >= deadline:
                    self._dispatch_apply(effect)
                    return
                self.root.after(APPLY_STATUS_POLL_MS, poll)
                return
            data = adapter.last_response_data(check_timestamp) or {}
            need_video = bool(data.get("needsVideo")) and not bool(data.get("videoAvailable", True))
            need_audio = bool(data.get("needsAudio")) and not bool(data.get("audioAvailable", True))
            premiere_hwnd = self.window_controller.previous_handle
            if (need_video or need_audio) and (premiere_hwnd or not IS_WINDOWS):
                self.view_model.set_status_override(tr("status_creating_track"))
                if IS_WINDOWS:
                    activate_window_handle_native(premiere_hwnd)
                elif self.is_open:
                    self.hide()
                    try:
                        self.window.hide()
                        self.app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
                    except Exception:
                        pass
                self.root.after(80, lambda: schedule_native_add_tracks_dialog(
                    self, premiere_hwnd, need_video=need_video, need_audio=need_audio,
                    on_done=lambda _confirmed: self._dispatch_apply(effect),
                ))
            else:
                self._dispatch_apply(effect)

        self.root.after(APPLY_STATUS_POLL_MS, poll)

    def _dispatch_apply(self, effect: dict):
        if (
            effect.get("type") == "generic_item"
            and IS_WINDOWS
            and not effect.get("_skipNativeGeneric")
            and self.window_controller is not None
            and self.window_controller.previous_handle
            and hasattr(self.execution_adapter, "snapshot_root_items")
        ):
            if self._try_native_generic_item_create(effect, self.window_controller.previous_handle):
                return
        self._dispatch_apply_uxp(effect)

    def _try_native_generic_item_create(self, effect: dict, premiere_hwnd: int) -> bool:
        """Create a generic item natively via Premiere's File > New WM_COMMAND (exact sequence res/FPS).

        Reuses an already-existing item via UXP in ~30 ms without any dialog; only triggers
        WM_COMMAND on first creation (and always for Color Matte so the user can pick a color).
        Returns False to fall back transparently to the bundled template_project.prproj path.
        """
        generic_key = str(effect.get("genericKey") or "").strip()
        if not generic_key:
            return False
        adapter = self.execution_adapter
        try:
            snap = adapter.snapshot_root_items(generic_key)
        except Exception:
            snap = None
        if snap is None:
            return False
        if snap.get("existingFound"):
            # Already in FX.palette_Assets at the active sequence's resolution -> instant UXP reuse.
            return False

        cmd_id, _label = premiere_menu.find_file_new_command_id(premiere_hwnd, generic_key)
        if cmd_id is None:
            return False

        baseline_ids = list(snap.get("itemIds") or [])
        expected_name = str(snap.get("expectedName") or "")
        item_name = str(effect.get("name") or generic_key)

        if self.is_open:
            # Skip the delayed _restore_previous_focus() when QML's playClose() finishes,
            # otherwise it steals focus away from Premiere's newly opened File > New dialog.
            self._skip_next_restore_focus = True
            self.hide()
            try:
                self.window.hide()
                self.app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            except Exception:
                pass

        activate_window_handle_native(premiere_hwnd)

        def is_hwnd_visible(hwnd: int | None) -> bool:
            if not hwnd or not IS_WINDOWS or USER32 is None:
                return False
            try:
                return bool(USER32.IsWindowVisible(wintypes.HWND(int(hwnd))))
            except Exception:
                return False

        def wait_for_dialog(exclude_hwnds: set[int], timeout_s: float) -> int | None:
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                fg = foreground_window_handle_native()
                if fg and fg not in exclude_hwnds and is_hwnd_visible(fg) and window_is_premiere(fg):
                    return fg
                time.sleep(0.03)
            return None

        def send_native_enter_key(hold_s: float = 0.04) -> bool:
            if not IS_WINDOWS or USER32 is None:
                return False
            # Wait briefly if the user's physical Enter key from the palette is still held down.
            release_deadline = time.monotonic() + 0.25
            while time.monotonic() < release_deadline:
                try:
                    if not (USER32.GetAsyncKeyState(0x0D) & 0x8000):
                        break
                except Exception:
                    break
                time.sleep(0.02)

            class _KEYBDINPUT(ctypes.Structure):
                _fields_ = [
                    ("wVk", wintypes.WORD),
                    ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t),
                ]

            class _MOUSEINPUT(ctypes.Structure):
                _fields_ = [
                    ("dx", wintypes.LONG),
                    ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t),
                ]

            class _HARDWAREINPUT(ctypes.Structure):
                _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

            class _INPUTUNION(ctypes.Union):
                _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]

            class _INPUT(ctypes.Structure):
                _anonymous_ = ("union",)
                _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]

            try:
                scan = int(USER32.MapVirtualKeyW(0x0D, 0)) & 0xFFFF
                down = _INPUT()
                down.type = 1
                down.ki = _KEYBDINPUT(0x0D, scan, 0, 0, 0)
                up = _INPUT()
                up.type = 1
                up.ki = _KEYBDINPUT(0x0D, scan, 0x0002, 0, 0)
                r1 = int(USER32.SendInput(1, ctypes.byref(down), ctypes.sizeof(_INPUT)))
                time.sleep(hold_s)
                r2 = int(USER32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_INPUT)))
                return r1 == 1 and r2 == 1
            except Exception:
                return send_native_shortcut(PremiereCommandShortcut(vk=0x0D))

        def wait_until_dialog_closes(dialog_hwnd: int | None, timeout_s: float) -> None:
            if not dialog_hwnd:
                return
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                fg = foreground_window_handle_native()
                if fg != dialog_hwnd and not is_hwnd_visible(dialog_hwnd):
                    return
                if fg != dialog_hwnd and fg == premiere_hwnd:
                    return
                time.sleep(0.08)

        def confirm_dialog(dialog_hwnd: int | None, retries: int = 4) -> int | None:
            if not dialog_hwnd:
                return None
            # Give Premiere's visible #32770 / DroverLord dialog time to finish focusing OK.
            time.sleep(0.25)
            active_dlg = dialog_hwnd
            fg_after_wait = foreground_window_handle_native()
            if fg_after_wait and fg_after_wait != premiere_hwnd and is_hwnd_visible(fg_after_wait) and window_is_premiere(fg_after_wait):
                active_dlg = fg_after_wait
            elif fg_after_wait == premiere_hwnd and not is_hwnd_visible(active_dlg):
                return active_dlg

            for attempt in range(retries):
                fg_now = foreground_window_handle_native()
                if fg_now == premiere_hwnd and not is_hwnd_visible(active_dlg):
                    return active_dlg
                if fg_now and fg_now != premiere_hwnd and fg_now != active_dlg and is_hwnd_visible(fg_now) and window_is_premiere(fg_now):
                    if attempt > 0:
                        return active_dlg
                    active_dlg = fg_now
                send_native_enter_key(0.04)
                wait_end = time.monotonic() + 0.30
                while time.monotonic() < wait_end:
                    fg_check = foreground_window_handle_native()
                    if fg_check != active_dlg or not is_hwnd_visible(active_dlg):
                        return active_dlg
                    time.sleep(0.04)
            return active_dlg

        def trigger_and_confirm_worker() -> None:
            try:
                time.sleep(0.08)
                initial_fg = foreground_window_handle_native()
                exclude = {premiere_hwnd}
                if initial_fg:
                    exclude.add(initial_fg)
                ok, _ = premiere_menu.trigger_file_new_generic_item(premiere_hwnd, generic_key)
                if not ok:
                    self.root.post(lambda: self._dispatch_apply_uxp(dict(effect, _skipNativeGeneric=True)))
                    return

                dlg1 = wait_for_dialog(exclude, 3.0)
                if generic_key == "bars_and_tone":
                    # Bars and Tone has rich format/audio options; let the user configure and click OK.
                    wait_until_dialog_closes(dlg1, 60.0)
                elif generic_key == "color_matte":
                    # 1) Auto-confirm Video Settings, 2) let user pick color, 3) auto-confirm Choose Name.
                    closed1 = confirm_dialog(dlg1)
                    exclude_picker = set(exclude)
                    for h in (dlg1, closed1):
                        if h:
                            exclude_picker.add(h)
                    picker = wait_for_dialog(exclude_picker, 3.0)
                    wait_until_dialog_closes(picker, 60.0)
                    exclude_name = set(exclude_picker)
                    if picker:
                        exclude_name.add(picker)
                    name_dlg = wait_for_dialog(exclude_name, 1.5)
                    if name_dlg:
                        custom_matte_name = str(effect.get("colorMatteName") or "").strip()
                        if custom_matte_name:
                            time.sleep(0.25)
                            fill_and_confirm_native_nest_dialog(custom_matte_name, type_name=True)
                            time.sleep(0.20)
                            if foreground_window_handle_native() == name_dlg and is_hwnd_visible(name_dlg):
                                confirm_dialog(name_dlg)
                        else:
                            confirm_dialog(name_dlg)
                elif generic_key == "universal_counting_leader":
                    # 1) Auto-confirm Video Settings, 2) let user adjust Leader Setup and click OK.
                    closed1 = confirm_dialog(dlg1)
                    exclude_setup = set(exclude)
                    for h in (dlg1, closed1):
                        if h:
                            exclude_setup.add(h)
                    setup_dlg = wait_for_dialog(exclude_setup, 2.5)
                    wait_until_dialog_closes(setup_dlg, 60.0)
                else:
                    # adjustment_layer, black_video, transparent_video -> single Video Settings dialog.
                    confirm_dialog(dlg1)
            except Exception as exc:
                app_log.log_exception("Native File > New trigger failed", exc)
                self.root.post(lambda: self._dispatch_apply_uxp(dict(effect, _skipNativeGeneric=True)))
                return

            self.root.post(start_polling_new_item)

        poll_state = {"deadline": 0.0}

        def start_polling_new_item() -> None:
            poll_state["deadline"] = time.monotonic() + 6.0
            poll_step()

        def poll_step() -> None:
            if not self.apply_controller.busy:
                return
            try:
                res = adapter.insert_newly_created_generic_item(
                    generic_key, baseline_ids, expected_name, timeout_ms=4000
                )
            except Exception:
                res = None
            if isinstance(res, dict) and res.get("found") is not False:
                record_item_usage(effect)
                if self._combo_queue:
                    self._advance_combo_queue()
                    return
                self._set_apply_busy(False)
                done_msg = tr("status_applied", name=item_name)
                self.view_model.set_status_override(done_msg)
                self._notify_if_closed(done_msg)
                return
            if time.monotonic() >= poll_state["deadline"]:
                self._set_apply_busy(False)
                msg = tr("status_no_response")
                self.view_model.set_status_override(msg)
                self._notify_if_closed(f"{item_name}: {msg}")
                return
            self.root.after(300, poll_step)

        threading.Thread(target=trigger_and_confirm_worker, daemon=True).start()
        return True

    def _dispatch_apply_uxp(self, effect: dict):
        try:
            command_timestamp = execute_effect_through_adapter(self, effect)
        except Exception as exc:
            # reset() re-enables the widgets through _on_apply_state_changed.
            self.apply_controller.reset()
            self.view_model.set_status_override(tr("status_send_failed"))
            self._notify_if_closed(tr("status_send_failed"))
            app_log.log_exception("Apply command failed", exc)
            return
        self.apply_controller.set_command_timestamp(command_timestamp)
        self._apply_started_at = time.perf_counter()
        self._apply_poll_job = self.root.after(
            APPLY_STATUS_INITIAL_DELAY_MS,
            self._poll_apply_status,
        )

    def _show_nest_options(self, effect: dict) -> None:
        self._pending_nest_effect = effect
        self.window.openNestPanel()

    def _show_color_matte_options(self, effect: dict) -> None:
        self._pending_nest_effect = effect
        self.window.openPromptPanel(
            "color_matte_dialog_question",
            "color_matte_name_label",
            "color_matte_name_hint",
            "color_matte_confirm",
        )

    def _close_nest_options(self, *, restore: bool) -> None:
        self.window.closeNestPanel()
        self._pending_nest_effect = None
        if restore:
            self.window.focusSearch()

    def _cancel_nest_options(self) -> None:
        self._close_nest_options(restore=True)
        self.view_model.set_status_override(tr("status_apply_cancelled"))

    def _confirm_nest_options(self, nest_name: str = "") -> None:
        effect = self._pending_nest_effect
        self._close_nest_options(restore=False)
        if not effect:
            return
        if effect.get("type") == "generic_item" and effect.get("genericKey") == "color_matte":
            updated = dict(effect)
            updated["colorMatteName"] = (nest_name or "").strip()
            updated["_colorMattePrompted"] = True
            self._begin_apply(updated)
            return
        nest_prefs = load_nest_preferences()
        effect = dict(effect)
        effect.update({
            # Premiere's own Nest (the profile's cmd.clip.nestify keystroke) unless the selection
            # spans several audio tracks, which only the plugin's createNest merges -- the route
            # the widget palette took and custom shortcuts still take.
            "nestMode": resolve_nest_mode("auto", self.execution_adapter),
            "nestName": (nest_name or "").strip(),
            "nestBin": nest_prefs["nestBin"],
            "nestPrefix": nest_prefs["nestPrefix"],
        })
        if self._execute_timeline_action(effect):
            return
        # The API route goes through the normal apply: busy state, status polling, auto-close.
        self._begin_apply(effect)

    def _execute_timeline_action(self, effect: dict) -> bool:
        if effect.get("action") != "nest":
            return False
        if effect.get("nestMode") != "premiere":
            return False
        shortcut, shortcut_file = find_premiere_command_shortcut("cmd.clip.nestify")
        if shortcut is None:
            message = tr("status_shortcut_unavailable")
            self.view_model.set_status_override(message)
            self._notify_if_closed(message)
            return True
        premiere_hwnd = self.window_controller.previous_handle
        if not premiere_hwnd:
            message = tr("status_premiere_window_unavailable")
            self.view_model.set_status_override(message)
            self._notify_if_closed(message)
            return True

        adapter = self.execution_adapter
        nest_prefs = load_nest_preferences()
        nest_prefix = str(effect.get("nestPrefix") or nest_prefs["nestPrefix"]).strip() or DEFAULT_NEST_PREFIX
        nest_name = str(effect.get("nestName", "")).strip()
        if not nest_name and hasattr(adapter, "next_nest_codename"):
            # Blank name = CEP's FXN-NNN codename, typed into Premiere's own dialog, exactly like
            # the API path resolves it before timeline.createNest.
            try:
                nest_name = adapter.next_nest_codename(prefix=nest_prefix) or ""
            except TypeError:
                nest_name = adapter.next_nest_codename() or ""
        bin_name = str(effect.get("nestBin") or nest_prefs["nestBin"] or DEFAULT_NEST_BIN)
        baseline_guids = adapter.snapshot_sequence_guids() if hasattr(adapter, "snapshot_sequence_guids") else None

        self.hide()

        def on_dialog_confirmed():
            if baseline_guids is None:
                return
            schedule_native_nest_organization(self, baseline_guids, nest_name, bin_name)

        def focus_then_send():
            activate_window_handle_native(premiere_hwnd)

            def dispatch():
                sent = send_native_shortcut(shortcut)
                if sent:
                    # The plugin names the nest and its clips once it exists; the dialog is only typed
                    # into when there is no plugin to do that (the snapshot above failed).
                    schedule_native_nest_dialog_confirmation(
                        self, premiere_hwnd, nest_name, on_confirmed=on_dialog_confirmed,
                        type_name=baseline_guids is None,
                    )

            dispatch_when_window_foreground(self, premiere_hwnd, dispatch, action="nest")

        self.root.after(CLOSE_ANIMATION_MS + 40, focus_then_send)
        return True

    def _execute_label_action(self, effect: dict) -> bool:
        effect_type = effect.get("type")
        if effect_type not in {"label_color", "label_group_action"}:
            return False
        label_index = int(effect.get("labelIndex", 0)) if effect_type == "label_color" else None
        command_name = f"cmd.edit.label.{label_index}" if label_index is not None else "cmd.edit.labelgroup"
        shortcut, shortcut_file = find_premiere_command_shortcut(command_name)
        if shortcut is None:
            message = tr("status_label_shortcut_unavailable")
            self.view_model.set_status_override(message)
            self._notify_if_closed(message)
            return True
        if not IS_WINDOWS:
            if not neutron_env.find_neutron_prefix():
                message = tr("status_premiere_window_unavailable")
                self.view_model.set_status_override(message)
                self._notify_if_closed(message)
                return True
            self.hide()
            record_item_usage(effect)

            def send_via_neutron():
                threading.Thread(
                    target=lambda: neutron_win32.send_premiere_key(
                        shortcut.vk,
                        ctrl=bool(shortcut.ctrl),
                        alt=bool(shortcut.alt),
                        shift=bool(shortcut.shift),
                    ),
                    daemon=True,
                ).start()

            self.root.after(CLOSE_ANIMATION_MS + 60, send_via_neutron)
            return True
        premiere_hwnd = self.window_controller.previous_handle
        if not premiere_hwnd:
            message = tr("status_premiere_window_unavailable")
            self.view_model.set_status_override(message)
            self._notify_if_closed(message)
            return True

        self.hide()
        record_item_usage(effect)

        def focus_then_send():
            activate_window_handle_native(premiere_hwnd)
            def dispatch():
                send_native_shortcut(shortcut)
            dispatch_when_window_foreground(self, premiere_hwnd, dispatch, action="set_label")

        self.root.after(CLOSE_ANIMATION_MS + 40, focus_then_send)
        return True

    def _apply_selected_with_placement(self, placement: str):
        self._apply_selected(transition_placement=placement)

    def _apply_at_index(self, index: int):
        if 0 <= index < self.view_model.results.rowCount():
            self.view_model.set_selected_index(index)
            self._apply_selected()

    def _apply_selected(self, transition_placement: str | None = None):
        if self.apply_controller.state in {"busy", "success"}:
            return
        effect = self._selected_payload()
        if not effect:
            return
        if effect.get("type") == "slash_command":
            insert_text = str(effect.get("command") or "")
            if insert_text:
                self.window.setProperty("searchText", insert_text)
                self.window.focusSearch()
            return
        if effect.get("type") == "combo":
            self._begin_combo_apply(effect)
            return
        if effect.get("type") == "timeline_action" and effect.get("action") == "nest":
            self._show_nest_options(effect)
            return
        if (
            effect.get("type") == "generic_item"
            and effect.get("genericKey") == "color_matte"
            and self.is_open
            and not effect.get("_colorMattePrompted")
        ):
            self._show_color_matte_options(effect)
            return
        if self._execute_label_action(effect):
            return
        if (
            effect.get("type") == "transition_video"
            and transition_placement in {"START", "END", "BOTH"}
        ):
            effect = dict(effect, transitionPlacement=transition_placement)
        self._begin_apply(effect)

    def _begin_combo_apply(self, combo: dict) -> None:
        steps = [dict(s) for s in (combo.get("steps") or []) if isinstance(s, dict)]
        if not steps:
            return
        record_item_usage(combo)
        self._combo_name = str(combo.get("name") or "Combo")
        self._combo_total = len(steps)
        self._combo_queue = steps
        self._advance_combo_queue()

    def _advance_combo_queue(self) -> None:
        if not self._combo_queue:
            done_name = self._combo_name
            self._combo_name = ""
            self._combo_total = 0
            self._set_apply_busy(False)
            done_msg = tr("status_applied", name=done_name)
            self.view_model.set_status_override(done_msg)
            self._apply_close_job = self.root.after(APPLY_SUCCESS_CLOSE_DELAY_MS, self._finish_successful_apply)
            return
        step_index = self._combo_total - len(self._combo_queue) + 1
        step = self._combo_queue.pop(0)
        self.view_model.set_status_override(f"{self._combo_name} ({step_index}/{self._combo_total})…")
        if step.get("type") in {"label_color", "label_group_action"}:
            self._execute_label_action(step)
            self.root.after(220, self._advance_combo_queue)
            return
        self.apply_controller.reset()
        self._begin_apply(step)

    def on_language_changed(self):
        """The tray switched language: retranslate the palette without a restart."""
        self.qml_host.retranslate()
        # Row badges and subtitles are built by build_result_row_model at recompute.
        self.view_model.refresh()
        # The Nest action's name is baked into the search index.
        self.loader.request_refresh(self.root, self._on_loader_snapshot_ready, force=True)
        general = getattr(self, "general_settings", None)
        if general is not None:
            general.refresh()
        if getattr(self, "shortcuts_settings", None) is not None:
            self.shortcuts_settings.refresh()
        if getattr(self, "aliases_settings", None) is not None:
            self.aliases_settings.refresh_targets()
        if getattr(self, "combos_settings", None) is not None:
            self.combos_settings.refresh_targets()
        if getattr(self, "diagnostics_settings", None) is not None:
            self.diagnostics_settings.refresh()

    def _manual_refresh(self):
        if self.apply_controller.state in {"busy", "success"}:
            return
        refresh = getattr(self.execution_adapter, "refresh_catalogs", None)
        if callable(refresh):
            refresh()
        self.view_model.set_status_override(tr("status_requesting_refresh"))
        self.loader.request_refresh(self.root, self._on_loader_snapshot_ready, force=True)

    def _on_loader_snapshot_ready(self, snapshot: LoaderSnapshot):
        global _ACTIVE_PREMIERE_VERSION
        print(f"[Watcher] Lista atualizada - {snapshot.count} efeitos")
        adapter_diag = self.execution_adapter.diagnostics() if hasattr(self.execution_adapter, "diagnostics") else {}
        if adapter_diag.get("premiere_version"):
            _ACTIVE_PREMIERE_VERSION = str(adapter_diag["premiere_version"])
        # The QML dot binds to vm.connectionState; there is no indicator to poke.
        self.view_model.set_connection_state(snapshot.connection_state)
        diagnostics = getattr(self, "diagnostics_settings", None)
        if diagnostics is not None and self.app_window is not None and self.app_window.isVisible():
            diagnostics.refresh()  # the catalog row changes with every reload
        general = getattr(self, "general_settings", None)
        if general is not None and self.app_window is not None and self.app_window.isVisible():
            general._refresh_favorites()
        if self.is_open:
            self._refresh_list()

    def schedule_configure_premiere_bindings(self) -> None:
        """Wait until Premiere exits, then configure missing `.kys` bindings automatically."""
        if self._bindings_wait_job is not None:
            self.root.after_cancel(self._bindings_wait_job)
            self._bindings_wait_job = None

        def poll():
            self._bindings_wait_job = None
            if premiere_is_running():
                self._bindings_wait_job = self.root.after(2000, poll)
                return
            kys_file = find_premiere_kys_file()
            note = ""
            if kys_file is None:
                note = tr("diag_bindings_no_profile")
            else:
                try:
                    result = premiere_kys.configure_kys_file(kys_file)
                    invalidate_label_preferences_cache()
                    added = int(result.get("added", 0))
                    note = (
                        tr("diag_bindings_configured", added=added, profile=kys_file.name)
                        if added > 0 else tr("diag_bindings_already_ok")
                    )
                except Exception as exc:
                    app_log.log_exception("Deferred Premiere .kys configuration failed", exc)
                    note = tr("diag_bindings_failed", error=str(exc))
            tray = getattr(self, "tray", None)
            if tray is not None and note:
                tray.notify(note)
            diagnostics = getattr(self, "diagnostics_settings", None)
            if diagnostics is not None:
                diagnostics._notes["premiere_bindings"] = note
                diagnostics.refresh()

        self._bindings_wait_job = self.root.after(2000, poll)

    def schedule_data_refresh(self):
        """Called by the file watcher, on watchdog's own thread. Qt timers may only be stopped
        from the thread that owns them (cancelling from here was refused with "killTimer:
        Timers cannot be stopped from another thread", so a burst of catalog writes reloaded once
        per event), so the work is handed to the UI thread."""
        self.root.post(self._schedule_data_refresh_on_ui)

    def _schedule_data_refresh_on_ui(self):
        if self._data_refresh_job is not None:
            self.root.after_cancel(self._data_refresh_job)
        self._data_refresh_job = self.root.after(RELOAD_COALESCE_MS, self._consume_data_refresh)

    def _consume_data_refresh(self):
        self._data_refresh_job = None
        self.loader.request_refresh(self.root, self._on_loader_snapshot_ready)

    def schedule_prfpset_refresh(self):
        """Called by watchdog when the user's .prfpset file changes in Premiere's profile."""
        self.root.post(self._schedule_prfpset_refresh_on_ui)

    def _schedule_prfpset_refresh_on_ui(self):
        if self._prfpset_refresh_job is not None:
            self.root.after_cancel(self._prfpset_refresh_job)
        self._prfpset_refresh_job = self.root.after(PRFSET_RELOAD_COALESCE_MS, self._consume_prfpset_refresh)

    def _consume_prfpset_refresh(self):
        self._prfpset_refresh_job = None
        print("[Presets] .prfpset alterado - atualizando catálogo...")
        refresh = getattr(self.execution_adapter, "refresh_effect_presets", None)
        if callable(refresh):
            refresh()

    def _start_file_watcher(self):
        self.loader.paths.data_dir.mkdir(parents=True, exist_ok=True)
        if HAS_WATCHDOG:
            handler = DataFilesChangeHandler(self)
            self._data_observer = Observer()
            for directory in watched_data_directories(self.loader.paths):
                self._data_observer.schedule(handler, str(directory), recursive=False)
            if HAS_UXP_ADAPTER and not os.environ.get("FX_PALETTE_DATA_DIR"):
                try:
                    prfpset_handler = PrfpsetFileChangeHandler(self, "Effect Presets and Custom Items.prfpset")
                    for profile_dir in find_all_prfpset_dirs():
                        self._data_observer.schedule(prfpset_handler, str(profile_dir), recursive=False)
                except Exception as exc:
                    app_log.log_exception("Failed to watch .prfpset directory", exc)
            self._data_observer.start()
            return

        def watch():
            if self.loader.needs_reload():
                self.loader.request_refresh(self.root, self._on_loader_snapshot_ready)
            self._watch_job = self.root.after(int(WATCH_INTERVAL * 1000), watch)

        self._watch_job = self.root.after(int(WATCH_INTERVAL * 1000), watch)

    def _anchor_window_to_pointer(self):
        pointer = QtGui.QCursor.pos()
        screen = self.app.screenAt(pointer) or self.app.primaryScreen()
        available = screen.availableGeometry() if screen else QtCore.QRect(0, 0, 1920, 1080)
        self.window_controller.anchor_to_pointer(
            pointer=(pointer.x(), pointer.y()),
            available=(available.x(), available.y(), available.width(), available.height()),
            position_chooser=choose_window_position_near_pointer,
        )

    def _window_hwnd(self) -> int | None:
        return self.window_controller.handle()

    def _report_focus_acquired(self, attempt: int):
        # Started only once the palette holds focus, so the click-through toggle can
        # never interfere with activation.
        if self.is_open:
            self.margin_pass_through.start()

    def _remember_previous_focus(self):
        self.window_controller.remember_previous_focus()

    def _restore_previous_focus(self):
        self.window_controller.restore_previous_focus()

    def _cancel_focus_attempts(self):
        self.window_controller.cancel_focus_attempts()

    def _force_focus_attempt(self, attempt: int = 0, max_attempts: int = OPEN_FOCUS_ATTEMPTS):
        self.window_controller.is_open = self.is_open
        self.window_controller.begin_focus_attempts(max_attempts)

    def show(self):
        if self.is_open:
            self.window.raise_()
            self.window.requestActivate()
            self._force_focus_attempt()
            return
        self._remember_previous_focus()
        self.is_open = True
        self.window_controller.is_open = True
        self.window.setProperty("searchText", "")
        # Resets the category and the result set in one go; _refresh_list() below recomputes.
        self.view_model.select_category("Todos")
        self._anchor_window_to_pointer()
        self.window.show()
        self.window.playOpen()
        self._refresh_list()
        self._force_focus_attempt()
        # Project items are read inside Premiere, which is costly, so the plugin is no longer polled
        # every few seconds: it is asked when the palette opens, and the list updates when it answers.
        refresh_live = getattr(self.execution_adapter, "refresh_live_catalogs", None)
        if callable(refresh_live):
            refresh_live()

    def hide(self):
        # Hiding never cancels an apply in flight: the poll keeps running and its result still
        # lands in the status strip. Refusing to hide here pinned a stuck apply (up to 45 s for a
        # generic item) on top of Premiere with no way out.
        if not self.is_open:
            return
        if self.window.property("nestPanelOpen"):
            self._close_nest_options(restore=False)
        self.is_open = False
        # The retry loop reads is_open from the controller; a stale True would keep it going.
        self.window_controller.is_open = False
        self._cancel_focus_attempts()
        self.margin_pass_through.stop()
        self.window.playClose()

    def _on_close_finished(self):
        """QML has finished the close animation; now the window can actually go away."""
        if self.is_open:
            return
        self.window.hide()
        if getattr(self, "_skip_next_restore_focus", False):
            self._skip_next_restore_focus = False
            return
        self._restore_previous_focus()

    def toggle(self):
        self.hide() if self.is_open else self.show()

    def _app_window_context(self) -> dict:
        """Section view-models the app window binds to; set before AppWindow.qml loads."""
        self.shortcuts_settings = ShortcutsViewModel(self._settings_services)
        self.aliases_settings = AliasesViewModel(self._settings_services)
        self.combos_settings = CombosViewModel(self._settings_services)
        # Aliases and combos are commands in the shortcut catalog too.
        self.aliases_settings.saved.connect(self.shortcuts_settings.refresh)
        self.combos_settings.saved.connect(self.shortcuts_settings.refresh)
        self.diagnostics_settings = DiagnosticsViewModel(self._settings_services)
        return {
            "general": self.general_settings,
            "shortcuts": self.shortcuts_settings,
            "aliases": self.aliases_settings,
            "combos": self.combos_settings,
            "diagnostics": self.diagnostics_settings,
        }

    def show_app_window(self, section: str = "general"):
        self.general_settings.refresh()  # start-up or language may have changed elsewhere
        if self.app_window is None:
            self.app_window = self.qml_host.load_app_window(self._app_window_context())
            self._shortcut_capture = install_shortcut_capture(
                self.app_window, self.general_settings, self.shortcuts_settings
            )
        else:
            self.shortcuts_settings.refresh()  # catalogs, aliases or Premiere's profile may have changed
            self.aliases_settings.refresh_targets()
            if self.combos_settings is not None:
                self.combos_settings.refresh()
            self.diagnostics_settings.refresh()
        window = self.app_window
        window.showSection(section)
        first_show = self._app_window_chrome is None
        window.show()
        if first_show:
            # The native frame is only replaced once the window has a real handle.
            self._app_window_chrome = WindowChrome(window, ChromeMetrics(
                title_height=int(window.property("chromeTitleHeight")),
                button_width=int(window.property("chromeButtonWidth")),
            ))
            self._app_window_chrome.attach()
        window.raise_()
        window.requestActivate()

    def request_exit(self):
        if self._exiting:
            return
        self._exiting = True
        self.root.after(0, self.root.destroy)

    def shutdown(self):
        if getattr(self, "shortcuts_settings", None) is not None:
            self.shortcuts_settings.flush(register=False)  # a change made just before quitting
        if getattr(self, "aliases_settings", None) is not None:
            self.aliases_settings.flush()
        if self.window_controller is not None:
            self.window_controller.cancel_focus_attempts()
        if getattr(self, "margin_pass_through", None) is not None:
            self.margin_pass_through.stop()
        if getattr(self, "_app_window_chrome", None) is not None:
            self._app_window_chrome.detach()
            self._app_window_chrome = None
        for job_name in (
            "_watch_job",
            "_data_refresh_job",
            "_prfpset_refresh_job",
            "_search_job",
            "_apply_poll_job",
            "_apply_close_job",
            "_bindings_wait_job",
        ):
            job = getattr(self, job_name, None)
            if job is not None:
                self.root.after_cancel(job)
                setattr(self, job_name, None)
        if self._data_observer is not None:
            try:
                self._data_observer.stop()
                self._data_observer.join(timeout=1.0)
            except Exception:
                pass
            self._data_observer = None
        if getattr(self, "qml_host", None) is not None:
            self.qml_host.shutdown()

    def run(self):
        self.root.mainloop()


class SystemTrayController:
    def __init__(self, palette: "QtEffectPalette"):
        self.palette = palette
        self.icon = None
        self._qt_tray = None
        self._qt_menu = None
        self._thread = None
        self.available = HAS_QT if not IS_WINDOWS else HAS_TRAY

    def _make_icon_image(self):
        if APP_ICON_PNG.exists():
            return Image.open(APP_ICON_PNG).convert("RGBA")
        return self._draw_fallback_icon_image()

    def _draw_fallback_icon_image(self):
        image = Image.new("RGBA", (64, 64), (15, 15, 17, 255))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((6, 6, 58, 58), radius=14, fill=(26, 26, 31, 255), outline=(91, 107, 248, 255), width=3)
        draw.rectangle((20, 16, 44, 24), fill=(61, 214, 140, 255))
        draw.rectangle((20, 30, 44, 38), fill=(91, 107, 248, 255))
        draw.rectangle((20, 44, 36, 50), fill=(245, 166, 35, 255))
        return image

    def _run_on_ui(self, callback):
        try:
            if self.palette.root and self.palette.root.winfo_exists():
                self.palette.root.after(0, callback)
        except Exception as exc:
            app_log.log_exception("System tray callback failed", exc)

    def _show_palette(self, icon=None, item=None):
        self._run_on_ui(self.palette.show)

    def _toggle_palette(self, icon=None, item=None):
        self._run_on_ui(self.palette.toggle)

    def _show_settings(self, icon=None, item=None):
        self._run_on_ui(lambda: self.palette.show_app_window("general"))

    def _edit_hotkeys(self, icon=None, item=None):
        self._run_on_ui(lambda: self.palette.show_app_window("shortcuts"))

    def _set_language(self, lang: str):
        if lang == CURRENT_LANGUAGE:
            return
        set_language(lang)
        # pystray calls this on its own thread; the palette lives on the Qt thread.
        self._run_on_ui(self.palette.on_language_changed)
        self.refresh_menu()

    def notify(self, message: str) -> None:
        """A balloon from the tray icon, for what a shortcut could not do with no palette open."""
        if self._qt_tray is not None:
            try:
                self._qt_tray.showMessage("FX.palette", message)
            except Exception as exc:
                app_log.log_exception("System tray notification failed", exc)
            return
        if self.icon is None:
            return
        try:
            self.icon.notify(message, "FX.palette")
        except Exception as exc:
            app_log.log_exception("System tray notification failed", exc)

    def refresh_menu(self):
        """Re-read the menu's labels (they are callables over tr())."""
        if self._qt_tray is not None:
            try:
                self._rebuild_qt_menu()
            except Exception:
                pass
            return
        if self.icon is not None:
            try:
                self.icon.update_menu()
            except Exception:
                pass

    def _quit(self, icon=None, item=None):
        def shutdown():
            try:
                self.stop()
            finally:
                self.palette.root.destroy()

        self._run_on_ui(shutdown)

    def _rebuild_qt_menu(self):
        menu = QtWidgets.QMenu()
        open_act = menu.addAction(tr("tray_open_palette"))
        open_act.triggered.connect(lambda: self._show_palette())
        toggle_act = menu.addAction(tr("tray_toggle_palette"))
        toggle_act.triggered.connect(lambda: self._toggle_palette())
        settings_act = menu.addAction(tr("tray_settings"))
        settings_act.triggered.connect(lambda: self._show_settings())
        hotkeys_act = menu.addAction(tr("tray_edit_hotkeys"))
        hotkeys_act.triggered.connect(lambda: self._edit_hotkeys())
        menu.addSeparator()
        lang_menu = menu.addMenu(tr("tray_language"))
        lang_group = QtGui.QActionGroup(lang_menu)
        lang_group.setExclusive(True)
        for code, label_key in (("en", "tray_language_en"), ("pt", "tray_language_pt")):
            act = lang_menu.addAction(tr(label_key))
            act.setCheckable(True)
            act.setChecked(CURRENT_LANGUAGE == code)
            act.triggered.connect(lambda _checked=False, c=code: self._set_language(c))
            lang_group.addAction(act)
        menu.addSeparator()
        quit_act = menu.addAction(tr("tray_quit"))
        quit_act.triggered.connect(lambda: self._quit())
        old_menu = self._qt_menu
        self._qt_menu = menu
        if self._qt_tray is not None:
            self._qt_tray.setContextMenu(menu)
        if old_menu is not None:
            old_menu.deleteLater()

    def _on_qt_tray_activated(self, reason):
        if reason in (
            QtWidgets.QSystemTrayIcon.ActivationReason.Trigger,
            QtWidgets.QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._toggle_palette()

    def _start_qt_tray(self):
        if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            app_log.log_warning("Qt system tray unavailable on this desktop")
            self.available = False
            return
        if APP_ICON_PNG.exists():
            tray_icon = QtGui.QIcon(str(APP_ICON_PNG))
        else:
            buf = QtCore.QBuffer()
            buf.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
            self._draw_fallback_icon_image().save(buf, "PNG")
            pix = QtGui.QPixmap()
            pix.loadFromData(bytes(buf.data()))
            tray_icon = QtGui.QIcon(pix)
        tray = QtWidgets.QSystemTrayIcon(tray_icon, self.palette.app)
        tray.setToolTip("FX.palette")
        tray.activated.connect(self._on_qt_tray_activated)
        self._qt_tray = tray
        self._rebuild_qt_menu()
        tray.show()

    def start(self):
        if not IS_WINDOWS and HAS_QT:
            try:
                self._start_qt_tray()
            except Exception as exc:
                self.available = False
                app_log.log_exception("Failed to start Qt system tray", exc)
            return

        if not self.available:
            app_log.log_warning("System tray unavailable: pystray/Pillow not installed")
            return

        try:
            menu = pystray.Menu(
                pystray.MenuItem(lambda item: tr("tray_open_palette"), self._show_palette, default=True),
                pystray.MenuItem(lambda item: tr("tray_toggle_palette"), self._toggle_palette),
                pystray.MenuItem(lambda item: tr("tray_settings"), self._show_settings),
                pystray.MenuItem(lambda item: tr("tray_edit_hotkeys"), self._edit_hotkeys),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    lambda item: tr("tray_language"),
                    pystray.Menu(
                        pystray.MenuItem(
                            lambda item: tr("tray_language_en"),
                            lambda: self._set_language("en"),
                            checked=lambda item: CURRENT_LANGUAGE == "en",
                            radio=True,
                        ),
                        pystray.MenuItem(
                            lambda item: tr("tray_language_pt"),
                            lambda: self._set_language("pt"),
                            checked=lambda item: CURRENT_LANGUAGE == "pt",
                            radio=True,
                        ),
                    ),
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(lambda item: tr("tray_quit"), self._quit),
            )
            self.icon = pystray.Icon("FX.palette", self._make_icon_image(), "FX.palette", menu)
            self._thread = threading.Thread(target=self.icon.run, daemon=True)
            self._thread.start()
        except Exception as exc:
            self.available = False
            app_log.log_exception("Failed to start system tray", exc)

    def stop(self):
        if self._qt_tray is not None:
            try:
                self._qt_tray.hide()
                self._qt_tray.deleteLater()
            except Exception:
                pass
            self._qt_tray = None
        if self._qt_menu is not None:
            try:
                self._qt_menu.deleteLater()
            except Exception:
                pass
            self._qt_menu = None
        if self.icon is None:
            return
        try:
            self.icon.stop()
        except Exception:
            pass
        self.icon = None


# --- Global hotkey listener ------------------------------------------------------------

class HotkeyListener:
    def __init__(self, palette: "QtEffectPalette"):
        self.palette = palette
        self._specs = self._build_specs()
        self._specs_by_id = {spec.id: spec for spec in self._specs}
        self._thread = None
        self._thread_id = None
        self._ready_event = threading.Event()
        self._registered_hotkey_ids: set[int] = set()
        self._fallback_hotkeys = None
        self._stopping = False
        self._native_backend_unavailable = False
        self._reload_lock = threading.Lock()
        self._registration_failures: list[str] = []
        self._failed_spec_ids: set[int] = set()
        self._foreground_hook = None
        self._foreground_proc = None

    def _build_specs(self) -> list[HotkeySpec]:
        core = load_core_shortcuts()
        palette_parsed = parse_hotkey_shortcut(core["paletteShortcut"]) or (MOD_CONTROL | MOD_NOREPEAT, VK_SPACE)
        specs = [
            HotkeySpec(
                id=1,
                name="toggle_palette",
                modifiers=palette_parsed[0],
                vk=palette_parsed[1],
                requires_premiere_focus=True,
                callback_name="toggle_palette",
            ),
        ]
        specs.extend(load_custom_hotkey_specs())
        return specs

    def _dispatch_hotkey(self, spec: HotkeySpec, *, focus_verified: bool = False):
        if spec.requires_premiere_focus and not focus_verified and not premiere_is_focused():
            return

        if spec.callback_name == "toggle_palette":
            self.palette.toggle()
        elif spec.callback_name == "quit":
            print("[App] Encerrando via atalho...")
            self.palette.request_exit()
        elif spec.callback_name == "custom_action" and spec.action:
            try:
                execute_configured_hotkey_action(self.palette, spec.action)
            except Exception as exc:
                app_log.log_exception("Custom hotkey action failed", exc)

    def _schedule_dispatch(self, spec: HotkeySpec, *, native_focus_checked: bool = False):
        try:
            if self.palette.root and self.palette.root.winfo_exists():
                if spec.requires_premiere_focus and native_focus_checked and not premiere_is_focused():
                    return
                callback = lambda spec=spec, checked=native_focus_checked: self._dispatch_hotkey(
                    spec,
                    focus_verified=checked,
                )
                if hasattr(self.palette.root, "post"):
                    self.palette.root.post(callback)
                else:
                    self.palette.root.after(0, callback)
        except Exception as exc:
            app_log.log_exception("Hotkey dispatch scheduling failed", exc)

    def _hotkey_error_text(self, error_code: int) -> str:
        if not error_code:
            return "erro desconhecido"
        try:
            return f"{error_code}: {ctypes.WinError(error_code)}"
        except Exception:
            return str(error_code)

    def _register_native_hotkey(self, user32, spec: HotkeySpec) -> bool:
        if user32.RegisterHotKey(None, spec.id, spec.modifiers, spec.vk):
            self._registered_hotkey_ids.add(spec.id)
            return True

        error_code = ctypes.get_last_error()
        error_text = self._hotkey_error_text(error_code)
        self._registration_failures.append(spec.name)
        self._failed_spec_ids.add(spec.id)
        if spec.name == "toggle_palette":
            print(f"[Hotkey] Ctrl+Espaco nao registrado: {error_text}")
        else:
            print(f"[Hotkey] {spec.name} nao registrado: {error_text}")
        return False

    @staticmethod
    def _premiere_only(spec: HotkeySpec) -> bool:
        """Custom shortcuts that act only in Premiere are held only while Premiere is in front,
        so their keys stay usable everywhere else (a bare "S" would otherwise be taken system-wide)."""
        return spec.callback_name == "custom_action" and spec.requires_premiere_focus

    def _probe_native_hotkey(self, user32, spec: HotkeySpec) -> bool:
        """Register and release at once: learns whether Windows would take the combination."""
        if self._register_native_hotkey(user32, spec):
            user32.UnregisterHotKey(None, spec.id)
            self._registered_hotkey_ids.discard(spec.id)
            return True
        return False

    def _arm_premiere_shortcuts(self, user32, armed: bool) -> None:
        for spec in self._specs:
            if not self._premiere_only(spec) or spec.id in self._failed_spec_ids:
                continue
            if armed and spec.id not in self._registered_hotkey_ids:
                if user32.RegisterHotKey(None, spec.id, spec.modifiers, spec.vk):
                    self._registered_hotkey_ids.add(spec.id)
            elif not armed and spec.id in self._registered_hotkey_ids:
                user32.UnregisterHotKey(None, spec.id)
                self._registered_hotkey_ids.discard(spec.id)

    def _watch_foreground(self, user32) -> None:
        """Arm or release the Premiere-only shortcuts whenever another window comes to the front.
        The hook's callbacks arrive through this thread's own message loop."""
        if not any(self._premiere_only(spec) for spec in self._specs):
            return
        WinEventProc = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                                          wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
        user32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE, WinEventProc,
                                           wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
        user32.SetWinEventHook.restype = wintypes.HANDLE
        user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]

        def on_foreground(_hook, _event, hwnd, _object, _child, _thread, _time):
            try:
                self._arm_premiere_shortcuts(user32, window_is_premiere(hwnd))
            except Exception as exc:
                app_log.log_exception("Arming Premiere shortcuts failed", exc)

        self._foreground_proc = WinEventProc(on_foreground)  # must outlive the hook
        self._foreground_hook = user32.SetWinEventHook(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None,
                                                       self._foreground_proc, 0, 0, WINEVENT_OUTOFCONTEXT)
        self._arm_premiere_shortcuts(user32, window_is_premiere(foreground_window_handle_native()))

    def _run_native_hotkey_loop(self):
        user32 = None
        try:
            self._native_backend_unavailable = False
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
            user32.RegisterHotKey.restype = wintypes.BOOL
            user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.UnregisterHotKey.restype = wintypes.BOOL
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
            user32.GetMessageW.restype = wintypes.BOOL
            user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
            user32.PeekMessageW.restype = wintypes.BOOL
            kernel32.GetCurrentThreadId.restype = wintypes.DWORD

            self._thread_id = int(kernel32.GetCurrentThreadId())
            msg = wintypes.MSG()
            user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)

            for spec in self._specs:
                if self._premiere_only(spec):
                    self._probe_native_hotkey(user32, spec)
                else:
                    self._register_native_hotkey(user32, spec)
            self._watch_foreground(user32)

            self._ready_event.set()
            if 1 in self._registered_hotkey_ids:
                palette_sc = load_core_shortcuts()["paletteShortcut"]
                print(f"[Hotkey] {palette_sc} ativo via RegisterHotKey")

            while not self._stopping:
                result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result == 0:
                    break
                if result == -1:
                    break
                if msg.message == WM_HOTKEY:
                    spec = self._specs_by_id.get(int(msg.wParam))
                    if spec is not None:
                        self._schedule_dispatch(spec, native_focus_checked=True)
        except Exception as exc:
            self._native_backend_unavailable = True
            app_log.log_exception("Native hotkey thread failed", exc)
            self._ready_event.set()
        finally:
            if user32 is not None:
                if self._foreground_hook:
                    try:
                        user32.UnhookWinEvent(self._foreground_hook)
                    except Exception:
                        pass
                    self._foreground_hook = None
                for hotkey_id in list(self._registered_hotkey_ids):
                    try:
                        user32.UnregisterHotKey(None, hotkey_id)
                    except Exception:
                        pass
                self._registered_hotkey_ids.clear()
            self._thread_id = None

    def _start_native_backend(self):
        self._ready_event.clear()
        self._stopping = False
        self._thread = threading.Thread(target=self._run_native_hotkey_loop, name="NativeHotkeyListener", daemon=True)
        self._thread.start()
        self._ready_event.wait(timeout=1.0)
        if self._native_backend_unavailable:
            self._thread.join(timeout=1.0)
            self._thread = None
            self._start_fallback_backend()

    def _fallback_bindings(self):
        bindings = {}
        for spec in self._specs:
            if spec.callback_name in {"toggle_palette", "quit", "custom_action"}:
                combination = hotkey_spec_to_pynput(spec)
                if combination is not None:
                    bindings[combination] = lambda spec=spec: self._schedule_dispatch(spec)
        return bindings

    def _start_fallback_backend(self):
        if not HAS_PYNPUT:
            print("[Aviso] pynput nao disponivel - hotkeys globais desativadas")
            return
        try:
            self._fallback_hotkeys = keyboard.GlobalHotKeys(self._fallback_bindings())
            self._fallback_hotkeys.start()
            print("[Hotkey] fallback pynput ativo")
            if not IS_WINDOWS and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
                print("[Hotkey] Wayland detectado: para atalho global confiavel sobre o Premiere, use o atalho do KDE -> `scripts/install_linux_desktop.py` (fxpalette --toggle)")
        except Exception as exc:
            app_log.log_exception("pynput fallback hotkey backend failed", exc)

    def start(self):
        self._stopping = False
        self._registration_failures.clear()
        self._failed_spec_ids.clear()
        if IS_WINDOWS:
            self._start_native_backend()
            return
        self._start_fallback_backend()

    def reload(self) -> tuple[str, ...]:
        """Replace registered shortcuts from settings without restarting the app."""
        with self._reload_lock:
            self.stop()
            self._specs = self._build_specs()
            self._specs_by_id = {spec.id: spec for spec in self._specs}
            self._native_backend_unavailable = False
            self.start()
            failures = tuple(self._registration_failures)
            return failures

    def failed_custom_entry_indexes(self) -> tuple[int, ...]:
        """Positions, in the saved "hotkeys" list, of the entries Windows refused to register."""
        return tuple(sorted(spec_id - CUSTOM_HOTKEY_START_ID for spec_id in self._failed_spec_ids
                            if spec_id >= CUSTOM_HOTKEY_START_ID))

    def core_shortcut_failures(self) -> tuple[bool, bool]:
        """Whether Windows refused the open-palette (1) or quit (3) global shortcut."""
        return (1 in self._failed_spec_ids, 3 in self._failed_spec_ids)

    def stop(self):
        self._stopping = True
        if self._thread is not None:
            thread_id = self._thread_id
            if thread_id is not None:
                try:
                    user32 = ctypes.WinDLL("user32", use_last_error=True)
                    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                    user32.PostThreadMessageW.restype = wintypes.BOOL
                    user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)
                except Exception as exc:
                    app_log.log_exception("Failed to stop native hotkey thread", exc)
            self._thread.join(timeout=1.0)
            self._thread = None

        if self._fallback_hotkeys is not None:
            try:
                self._fallback_hotkeys.stop()
            except Exception:
                pass
            self._fallback_hotkeys = None


def create_palette() -> "QtEffectPalette":
    return QtEffectPalette()


def run_smoke_test(report_path: Path) -> int:
    """Self-check for a packaged build: load the palette and every app-window section, write what
    QML reported to `report_path` (JSON) and exit -- 0 when everything loaded without a warning.
    The release exe has no console and writes no log, so this is how a build proves its QML, fonts
    and Qt plugins were all bundled. No tray, hotkeys or single-instance lock; never raises (a
    windowed exe would otherwise stop on a traceback dialog and hang the build)."""
    report = {"version": APP_VERSION, "frozen": bool(getattr(sys, "frozen", False)), "sections": [],
              "qml_warnings": [], "error": ""}
    palette = None
    try:
        if not HAS_UXP_ADAPTER or PremiereUxpExecutionAdapter is None:
            report["error"] = "UXP execution adapter failed to import"
        else:
            palette = create_palette()
            window = palette.qml_host.load_app_window(palette._app_window_context())
            if window is None:
                report["error"] = "AppWindow.qml did not load"
            else:
                for section in ("general", "shortcuts", "aliases", "combos", "diagnostics"):
                    window.showSection(section)
                    palette.app.processEvents()
                    if window.property("section") == section:
                        report["sections"].append(section)
            report["qml_warnings"] = [str(warning) for warning in palette.qml_host.warnings]
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if palette is not None:
            try:
                palette.shutdown()
            except Exception:
                pass
    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    except OSError:
        return 2
    return 0 if not report["error"] and not report["qml_warnings"] else 1


# --- Linux single-instance IPC (Wayland / KDE global shortcut bridge) ------------------

_LINUX_CLI_COMMANDS = {
    "--toggle": "toggle",
    "--open": "open",
    "--settings": "settings",
    "--quit": "quit",
}


def parse_linux_cli_command(argv: list[str]) -> str | None:
    for arg in argv[1:]:
        if arg in _LINUX_CLI_COMMANDS:
            return _LINUX_CLI_COMMANDS[arg]
    return None


def send_linux_control_command(command: str, timeout_ms: int = 350) -> bool:
    """Send a control command to an already-running Linux companion instance."""
    if IS_WINDOWS or QtNetwork is None:
        return False
    sock_path = neutron_env.control_socket_path()
    socket = QtNetwork.QLocalSocket()
    socket.connectToServer(sock_path)
    if not socket.waitForConnected(timeout_ms):
        return False
    socket.write((command.strip() + "\n").encode("utf-8"))
    socket.flush()
    socket.waitForBytesWritten(timeout_ms)
    socket.disconnectFromServer()
    return True


class LinuxControlServer:
    """Single-instance Unix domain socket server allowing KDE/Wayland shortcuts to drive the app."""

    def __init__(self, palette: "QtEffectPalette"):
        self.palette = palette
        self._server = None
        self._socket_path = neutron_env.control_socket_path()

    def start(self) -> bool:
        if IS_WINDOWS or QtNetwork is None:
            return True
        # Remove stale socket left behind after an unclean exit.
        QtNetwork.QLocalServer.removeServer(self._socket_path)
        server = QtNetwork.QLocalServer()
        if not server.listen(self._socket_path):
            print(f"[IPC] Nao foi possivel abrir socket {self._socket_path}: {server.errorString()}")
            return False
        server.newConnection.connect(self._on_connection)
        self._server = server
        return True

    def stop(self) -> None:
        if self._server is None:
            return
        try:
            self._server.close()
        except Exception:
            pass
        try:
            QtNetwork.QLocalServer.removeServer(self._socket_path)
        except Exception:
            pass
        self._server = None

    def _on_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            if conn is None:
                continue
            conn.readyRead.connect(lambda c=conn: self._handle_client(c))
            conn.disconnected.connect(conn.deleteLater)

    def _handle_client(self, conn) -> None:
        raw = bytes(conn.readAll()).decode("utf-8", errors="ignore").strip().lower()
        if not raw:
            return
        cmd = raw.splitlines()[0].strip()
        if cmd == "toggle":
            self.palette.toggle()
        elif cmd == "open":
            self.palette.show()
        elif cmd == "settings":
            self.palette.show_app_window("general")
        elif cmd == "quit":
            self.palette.request_exit()
        conn.disconnectFromServer()


# --- Entry point -----------------------------------------------------------------------

def main():
    if not HAS_QT:
        print("[App] PySide6 nao encontrado - instale as dependencias: pip install -r companion/requirements.txt")
        sys.exit(2)
    if "--smoke-test" in sys.argv:
        index = sys.argv.index("--smoke-test")
        report = sys.argv[index + 1] if index + 1 < len(sys.argv) else str(DATA_DIR / "smoke_test.json")
        sys.exit(run_smoke_test(Path(report)))

    cli_command = parse_linux_cli_command(sys.argv) if not IS_WINDOWS else None
    if not IS_WINDOWS:
        # Probe an existing Linux instance first (works for both --toggle/--quit and plain relaunch).
        if send_linux_control_command(cli_command or "toggle"):
            return
        if cli_command == "quit":
            return

    if not acquire_single_instance_lock():
        print("[App] FX.palette ja esta em execucao")
        return

    print("=" * 52)
    print("  Premiere Pro FX.palette")
    print("  Atalho     : Ctrl+Espaco")
    print("  Encerrar   : Ctrl+Q")
    print(f"  Catalogos  : {DATA_DIR}")
    print(f"  Settings   : {SETTINGS_FILE}")
    print(f"  Transporte : ws://localhost:{TRANSPORT_PORT}")
    if not IS_WINDOWS:
        neutron_prefix = neutron_env.find_neutron_prefix()
        print(f"  Neutron    : {neutron_prefix or '(nao detectado)'}")
    print("=" * 52)

    palette = create_palette()
    control_server = LinuxControlServer(palette) if not IS_WINDOWS else None
    if control_server is not None:
        control_server.start()
    tray    = SystemTrayController(palette)
    palette.tray = tray
    hotkey  = HotkeyListener(palette)
    palette.hotkey_listener = hotkey
    hotkey.start()
    tray.start()

    if cli_command in {"toggle", "open"}:
        palette.root.after(150, palette.show)
    elif cli_command == "settings":
        palette.root.after(150, lambda: palette.show_app_window("general"))

    try:
        palette.run()
    except KeyboardInterrupt:
        print("\n[App] Encerrando...")
    except Exception as exc:
        app_log.log_exception("Unhandled app exception", exc)
        raise
    finally:
        if control_server is not None:
            control_server.stop()
        tray.stop()
        palette.shutdown()
        hotkey.stop()
        release_single_instance_lock()


if __name__ == "__main__":
    main()
