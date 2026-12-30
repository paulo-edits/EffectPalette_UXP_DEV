"""View-models for the app window's sections.

Pure Python QObjects: no QML, and no import of app.py. Every rule runs against an injected
SettingsServices (app.py supplies AppSettingsServices; the tests supply a fake), the same
pattern as the palette's QueryServices. Changes apply immediately -- there is no Save.
"""

from __future__ import annotations

import json
import sys
from typing import Protocol

from PySide6 import QtCore

from shortcut_keys import MODIFIER_VKS, VK_BACK, VK_DELETE, VK_ESCAPE, shortcut_text

LANGUAGES = (("en", "English"), ("pt", "Português"))
UI_DENSITY_CODES = ("ultra", "compact", "comfortable")


class SettingsServices(Protocol):
    def current_language(self) -> str: ...
    def set_language(self, code: str) -> None: ...        # saves, then switches palette and tray live
    def load_preferences(self) -> dict: ...                # {"animations": bool, "reconstructEasing": bool}
    def save_preferences(self, *, animations: bool, reconstruct_easing: bool) -> None: ...
    def startup_enabled(self) -> bool: ...
    def set_startup_enabled(self, enabled: bool) -> bool: ...  # False when Windows refused
    def load_core_shortcuts(self) -> dict: ...               # {"paletteShortcut": str, "quitShortcut": str}
    def save_core_shortcuts(self, *, palette_shortcut: str, quit_shortcut: str) -> tuple[bool, bool]: ...
    def favorites_count(self) -> int: ...
    def template_project_path(self) -> str: ...
    def open_template_project(self) -> bool: ...
    def open_template_folder(self) -> bool: ...
    def custom_favorites(self) -> list[dict]: ...
    def pick_and_add_custom_favorites(self) -> list[dict]: ...
    def remove_custom_favorite(self, media_path: str) -> list[dict]: ...
    def translate(self, key: str, **kwargs) -> str: ...
    # Shortcuts
    def premiere_labels(self) -> list[dict]: ...           # [{"name", "labelIndex"}]
    def alias_entries(self) -> list[dict]: ...             # [{"alias", "target"}]
    def catalog_items(self) -> list[dict]: ...             # the loader's items: {"type", "name", "category"}
    def hotkey_entries(self) -> list[dict]: ...
    def save_hotkey_entries(self, entries: list[dict]) -> None: ...
    def reload_hotkeys(self) -> tuple[int, ...]: ...       # positions of the entries Windows refused
    def premiere_shortcut_conflicts(self) -> dict: ...     # parse_shortcut(...) -> ("Premiere command", ...)
    def parse_shortcut(self, text: str): ...               # comparable value, or None when invalid
    def normalize(self, text: str) -> str: ...
    # Aliases
    def save_alias_entries(self, entries: list[dict]) -> None: ...
    def alias_target_exists(self, target: str, entries: list[dict]) -> bool: ...  # the search finds it
    def alias_targets(self) -> list[dict]: ...             # [{"name", "category", "query", "kind"}]
    # Diagnostics
    def diagnostics(self) -> list[dict]: ...     # rows: key, name, healthy, details, recommendation, action
    def run_diagnostic_action(self, action: str) -> str: ...  # a note for the row, or ""
    def reload_catalogs(self) -> bool: ...       # False when the plugin isn't connected
    def app_version(self) -> str: ...
    def log_path(self) -> str: ...               # "" in the release build (no log)
    def open_log(self) -> None: ...


class GeneralSettingsViewModel(QtCore.QObject):
    languageChanged = QtCore.Signal()
    uiDensityChanged = QtCore.Signal()
    animationsChanged = QtCore.Signal()
    reconstructEasingChanged = QtCore.Signal()
    nativePresetApplyChanged = QtCore.Signal()
    startWithWindowsChanged = QtCore.Signal()
    startupErrorChanged = QtCore.Signal()
    coreShortcutsChanged = QtCore.Signal()
    capturingChanged = QtCore.Signal()
    shortcutErrorsChanged = QtCore.Signal()
    favoritesChanged = QtCore.Signal()
    nestConfigChanged = QtCore.Signal()
    backupStatusChanged = QtCore.Signal()

    DEFAULT_PALETTE_SHORTCUT = "Ctrl+Space"
    DEFAULT_QUIT_SHORTCUT = "Ctrl+Q"
    DEFAULT_NEST_BIN = "Nested Clips"
    DEFAULT_NEST_PREFIX = "FXN-"

    def __init__(self, services: SettingsServices, parent=None):
        super().__init__(parent)
        self._services = services
        self._language = ""
        self._ui_density = "compact"
        self._animations = True
        self._reconstruct_easing = True
        self._native_preset_apply = True
        self._start_with_windows = False
        self._startup_error = ""
        self._palette_shortcut = self.DEFAULT_PALETTE_SHORTCUT
        self._quit_shortcut = self.DEFAULT_QUIT_SHORTCUT
        self._capturing_key = ""
        self._palette_shortcut_error = ""
        self._quit_shortcut_error = ""
        self._favorites_count = 0
        self._template_path = ""
        self._favorites_error = ""
        self._custom_favorites: list[dict] = []
        self._nest_bin = self.DEFAULT_NEST_BIN
        self._nest_prefix = self.DEFAULT_NEST_PREFIX
        self._backup_status = ""
        self._backup_error = ""
        self.refresh()

    # --- properties -----------------------------------------------------------------

    @QtCore.Property(str, notify=languageChanged)
    def language(self) -> str:
        return self._language

    @QtCore.Property(int, notify=languageChanged)
    def languageIndex(self) -> int:
        codes = [code for code, _label in LANGUAGES]
        return codes.index(self._language) if self._language in codes else 0

    @QtCore.Property("QVariantList", constant=True)
    def languages(self) -> list:
        return [{"code": code, "label": label} for code, label in LANGUAGES]

    @QtCore.Property(str, notify=uiDensityChanged)
    def uiDensity(self) -> str:
        return self._ui_density

    @QtCore.Property(int, notify=uiDensityChanged)
    def uiDensityIndex(self) -> int:
        return UI_DENSITY_CODES.index(self._ui_density) if self._ui_density in UI_DENSITY_CODES else 1

    @QtCore.Property("QVariantList", notify=languageChanged)
    def uiDensities(self) -> list:
        return [
            {"code": code, "label": self._services.translate(f"ui_density_{code}")}
            for code in UI_DENSITY_CODES
        ]

    @QtCore.Property(bool, notify=animationsChanged)
    def animations(self) -> bool:
        return self._animations

    @QtCore.Property(bool, notify=reconstructEasingChanged)
    def reconstructEasing(self) -> bool:
        return self._reconstruct_easing

    @QtCore.Property(bool, notify=nativePresetApplyChanged)
    def nativePresetApply(self) -> bool:
        return self._native_preset_apply

    @QtCore.Property(bool, constant=True)
    def nativePresetApplyAvailable(self) -> bool:
        return sys.platform == "win32"

    @QtCore.Property(bool, constant=True)
    def useCustomTitleBar(self) -> bool:
        return sys.platform == "win32"

    @QtCore.Property(bool, notify=startWithWindowsChanged)
    def startWithWindows(self) -> bool:
        return self._start_with_windows

    @QtCore.Property(str, notify=startupErrorChanged)
    def startupError(self) -> str:
        return self._startup_error

    @QtCore.Property(str, notify=coreShortcutsChanged)
    def paletteShortcut(self) -> str:
        return self._palette_shortcut

    @QtCore.Property(str, notify=coreShortcutsChanged)
    def quitShortcut(self) -> str:
        return self._quit_shortcut

    @QtCore.Property(bool, notify=capturingChanged)
    def capturing(self) -> bool:
        return bool(self._capturing_key)

    @QtCore.Property(str, notify=capturingChanged)
    def capturingKey(self) -> str:
        return self._capturing_key

    @QtCore.Property(str, notify=shortcutErrorsChanged)
    def paletteShortcutError(self) -> str:
        return self._palette_shortcut_error

    @QtCore.Property(str, notify=shortcutErrorsChanged)
    def quitShortcutError(self) -> str:
        return self._quit_shortcut_error

    @QtCore.Property(str, notify=favoritesChanged)
    def favoritesSummary(self) -> str:
        return self._services.translate("settings_favorites_summary", count=self._favorites_count)

    @QtCore.Property(bool, notify=favoritesChanged)
    def templateAvailable(self) -> bool:
        return bool(self._template_path)

    @QtCore.Property(str, notify=favoritesChanged)
    def favoritesError(self) -> str:
        return self._favorites_error

    @QtCore.Property("QVariantList", notify=favoritesChanged)
    def customFavorites(self) -> list[dict]:
        return [dict(entry) for entry in self._custom_favorites]

    @QtCore.Property(str, notify=nestConfigChanged)
    def nestBin(self) -> str:
        return self._nest_bin

    @QtCore.Property(str, notify=nestConfigChanged)
    def nestPrefix(self) -> str:
        return self._nest_prefix

    @QtCore.Property(str, notify=backupStatusChanged)
    def backupStatus(self) -> str:
        return self._backup_status

    @QtCore.Property(str, notify=backupStatusChanged)
    def backupError(self) -> str:
        return self._backup_error

    # --- commands -------------------------------------------------------------------

    @QtCore.Slot()
    def refresh(self) -> None:
        """Re-read everything; settings can change elsewhere (the tray's language menu)."""
        prefs = self._services.load_preferences()
        self._set("_language", self._services.current_language(), self.languageChanged)
        density_loader = getattr(self._services, "ui_density", None)
        density = str(density_loader() if callable(density_loader) else "compact").strip().lower()
        if density not in UI_DENSITY_CODES:
            density = "compact"
        self._set("_ui_density", density, self.uiDensityChanged)
        self._set("_animations", bool(prefs.get("animations", True)), self.animationsChanged)
        self._set("_reconstruct_easing", bool(prefs.get("reconstructEasing", True)),
                  self.reconstructEasingChanged)
        self._set("_native_preset_apply", bool(prefs.get("nativePresetApply", True)),
                  self.nativePresetApplyChanged)
        self._set("_start_with_windows", bool(self._services.startup_enabled()),
                  self.startWithWindowsChanged)
        core = self._services.load_core_shortcuts()
        self._set("_palette_shortcut", str(core.get("paletteShortcut") or self.DEFAULT_PALETTE_SHORTCUT),
                  self.coreShortcutsChanged)
        quit_val = core.get("quitShortcut", self.DEFAULT_QUIT_SHORTCUT)
        self._set("_quit_shortcut", "" if quit_val is None else str(quit_val),
                  self.coreShortcutsChanged)
        loader = getattr(self._services, "load_nest_preferences", None)
        nest_prefs = loader() if callable(loader) else {}
        self._set("_nest_bin", str(nest_prefs.get("nestBin") or self.DEFAULT_NEST_BIN), self.nestConfigChanged)
        self._set("_nest_prefix", str(nest_prefs.get("nestPrefix") or self.DEFAULT_NEST_PREFIX), self.nestConfigChanged)
        self._refresh_favorites()

    @QtCore.Slot(str)
    def set_ui_density(self, density: str) -> None:
        clean = str(density or "compact").strip().lower()
        if clean not in UI_DENSITY_CODES or clean == self._ui_density:
            return
        saver = getattr(self._services, "set_ui_density", None)
        if callable(saver):
            saver(clean)
        self._set("_ui_density", clean, self.uiDensityChanged)

    @QtCore.Slot(str)
    def set_nest_bin(self, value: str) -> None:
        clean = str(value or "").strip() or self.DEFAULT_NEST_BIN
        if clean == self._nest_bin:
            return
        saver = getattr(self._services, "save_nest_preferences", None)
        if callable(saver):
            saver(nest_bin=clean, nest_prefix=self._nest_prefix)
        self._set("_nest_bin", clean, self.nestConfigChanged)

    @QtCore.Slot(str)
    def set_nest_prefix(self, value: str) -> None:
        clean = str(value or "").strip() or self.DEFAULT_NEST_PREFIX
        if clean == self._nest_prefix:
            return
        saver = getattr(self._services, "save_nest_preferences", None)
        if callable(saver):
            saver(nest_bin=self._nest_bin, nest_prefix=clean)
        self._set("_nest_prefix", clean, self.nestConfigChanged)

    @QtCore.Slot()
    def export_settings(self) -> None:
        self._set("_backup_error", "", self.backupStatusChanged)
        exporter = getattr(self._services, "export_settings_dialog", None)
        if not callable(exporter):
            return
        ok, message = exporter()
        if ok:
            self._set("_backup_status", message, self.backupStatusChanged)
        elif message:
            self._set("_backup_error", message, self.backupStatusChanged)

    @QtCore.Slot()
    def import_settings(self) -> None:
        self._set("_backup_error", "", self.backupStatusChanged)
        importer = getattr(self._services, "import_settings_dialog", None)
        if not callable(importer):
            return
        ok, message = importer()
        if ok:
            self._set("_backup_status", message, self.backupStatusChanged)
            self.refresh()
        elif message:
            self._set("_backup_error", message, self.backupStatusChanged)

    @QtCore.Slot(str)
    def set_language(self, code: str) -> None:
        if code not in dict(LANGUAGES) or code == self._language:
            return
        self._services.set_language(code)
        self._set("_language", code, self.languageChanged)

    def _save_prefs(self, *, animations: bool, reconstruct_easing: bool, native_preset_apply: bool) -> None:
        try:
            self._services.save_preferences(
                animations=animations,
                reconstruct_easing=reconstruct_easing,
                native_preset_apply=native_preset_apply,
            )
        except TypeError:
            self._services.save_preferences(
                animations=animations,
                reconstruct_easing=reconstruct_easing,
            )

    @QtCore.Slot(bool)
    def set_animations(self, on: bool) -> None:
        if bool(on) == self._animations:
            return
        self._save_prefs(
            animations=bool(on),
            reconstruct_easing=self._reconstruct_easing,
            native_preset_apply=self._native_preset_apply,
        )
        self._set("_animations", bool(on), self.animationsChanged)

    @QtCore.Slot(bool)
    def set_reconstruct_easing(self, on: bool) -> None:
        if bool(on) == self._reconstruct_easing:
            return
        self._save_prefs(
            animations=self._animations,
            reconstruct_easing=bool(on),
            native_preset_apply=self._native_preset_apply,
        )
        self._set("_reconstruct_easing", bool(on), self.reconstructEasingChanged)

    @QtCore.Slot(bool)
    def set_native_preset_apply(self, on: bool) -> None:
        if bool(on) == self._native_preset_apply:
            return
        self._save_prefs(
            animations=self._animations,
            reconstruct_easing=self._reconstruct_easing,
            native_preset_apply=bool(on),
        )
        self._set("_native_preset_apply", bool(on), self.nativePresetApplyChanged)

    @QtCore.Slot(bool)
    def set_start_with_windows(self, on: bool) -> None:
        if bool(on) == self._start_with_windows:
            return
        allowed = self._services.set_startup_enabled(bool(on))
        state = bool(on) if allowed else bool(self._services.startup_enabled())
        self._set("_start_with_windows", state, self.startWithWindowsChanged)
        error = "" if allowed else self._services.translate("settings_startup_failed")
        self._set("_startup_error", error, self.startupErrorChanged)

    @QtCore.Slot(str)
    def begin_capture(self, which: str) -> None:
        if which in {"palette", "quit"}:
            self._set(f"_{which}_shortcut_error", "", self.shortcutErrorsChanged)
            self._set("_capturing_key", which, self.capturingChanged)

    @QtCore.Slot()
    def cancel_capture(self) -> None:
        self._set("_capturing_key", "", self.capturingChanged)

    @QtCore.Slot()
    def clear_quit_shortcut(self) -> None:
        self._set("_quit_shortcut_error", "", self.shortcutErrorsChanged)
        if self._quit_shortcut:
            palette_refused, quit_refused = self._services.save_core_shortcuts(
                palette_shortcut=self._palette_shortcut,
                quit_shortcut="",
            )
            self._set("_quit_shortcut", "", self.coreShortcutsChanged)
            self._apply_shortcut_save_errors(palette_refused, quit_refused)

    @QtCore.Slot()
    def reset_palette_shortcut(self) -> None:
        self.assign_core_shortcut("palette", self.DEFAULT_PALETTE_SHORTCUT)

    @QtCore.Slot(str, str)
    def assign_core_shortcut(self, which: str, shortcut: str) -> None:
        if which not in {"palette", "quit"}:
            return
        translate, parse = self._services.translate, self._services.parse_shortcut
        error_attr = f"_{which}_shortcut_error"
        self._set(error_attr, "", self.shortcutErrorsChanged)
        if which == "quit" and not shortcut:
            self.clear_quit_shortcut()
            return
        parsed = parse(shortcut) if shortcut else None
        if parsed is None:
            self._set(error_attr, translate("shortcuts_invalid"), self.shortcutErrorsChanged)
            return
        other_combo = self._quit_shortcut if which == "palette" else self._palette_shortcut
        if other_combo and parse(other_combo) == parsed:
            self._set(error_attr, translate("settings_shortcut_conflict", shortcut=shortcut),
                      self.shortcutErrorsChanged)
            return
        custom_owner = next(
            (entry.get("name") or shortcut for entry in self._services.hotkey_entries()
             if parse(entry.get("shortcut", "")) == parsed),
            None,
        )
        if custom_owner is not None:
            self._set(error_attr, translate("shortcuts_duplicate", shortcut=shortcut, name=custom_owner),
                      self.shortcutErrorsChanged)
            return
        new_palette = shortcut if which == "palette" else self._palette_shortcut
        new_quit = shortcut if which == "quit" else self._quit_shortcut
        palette_refused, quit_refused = self._services.save_core_shortcuts(
            palette_shortcut=new_palette,
            quit_shortcut=new_quit,
        )
        self._set("_palette_shortcut", new_palette, self.coreShortcutsChanged)
        self._set("_quit_shortcut", new_quit, self.coreShortcutsChanged)
        self._apply_shortcut_save_errors(palette_refused, quit_refused)

    def _apply_shortcut_save_errors(self, palette_refused: bool, quit_refused: bool) -> None:
        msg = self._services.translate("shortcuts_register_failed")
        self._set("_palette_shortcut_error", msg if palette_refused else "", self.shortcutErrorsChanged)
        self._set("_quit_shortcut_error", msg if quit_refused else "", self.shortcutErrorsChanged)

    def handle_key(self, vk: int, *, ctrl: bool, alt: bool, shift: bool, win: bool) -> None:
        which = self._capturing_key
        if not which:
            return
        plain = not (ctrl or alt or shift or win)
        if plain and vk == VK_ESCAPE:
            self._set("_capturing_key", "", self.capturingChanged)
        elif plain and vk in (VK_BACK, VK_DELETE):
            self._set("_capturing_key", "", self.capturingChanged)
            if which == "quit":
                self.clear_quit_shortcut()
            else:
                self.reset_palette_shortcut()
        elif vk not in MODIFIER_VKS:
            self._set("_capturing_key", "", self.capturingChanged)
            self.assign_core_shortcut(which, shortcut_text(vk, ctrl=ctrl, alt=alt, shift=shift, win=win) or "")

    def _refresh_favorites(self) -> None:
        self._favorites_count = int(self._services.favorites_count())
        self._template_path = str(self._services.template_project_path() or "")
        self._custom_favorites = [dict(entry) for entry in self._services.custom_favorites()]
        self.favoritesChanged.emit()

    @QtCore.Slot()
    def open_template_project(self) -> None:
        ok = self._services.open_template_project()
        self._favorites_error = "" if ok else self._services.translate("settings_favorites_template_missing")
        self.favoritesChanged.emit()

    @QtCore.Slot()
    def open_template_folder(self) -> None:
        ok = self._services.open_template_folder()
        self._favorites_error = "" if ok else self._services.translate("settings_favorites_template_missing")
        self.favoritesChanged.emit()

    @QtCore.Slot()
    def add_custom_favorite(self) -> None:
        self._favorites_error = ""
        updated = self._services.pick_and_add_custom_favorites()
        self._custom_favorites = [dict(entry) for entry in updated]
        self._favorites_count = int(self._services.favorites_count())
        self.favoritesChanged.emit()

    @QtCore.Slot(str)
    def remove_custom_favorite(self, media_path: str) -> None:
        self._favorites_error = ""
        updated = self._services.remove_custom_favorite(media_path)
        self._custom_favorites = [dict(entry) for entry in updated]
        self._favorites_count = int(self._services.favorites_count())
        self.favoritesChanged.emit()

    def _set(self, attribute: str, value, signal) -> None:
        if getattr(self, attribute) != value:
            setattr(self, attribute, value)
            signal.emit()


# --- Shortcuts --------------------------------------------------------------------------

ASSIGNED_ONLY = "__assigned__"

ITEM_TYPE_CATEGORIES = {
    "video": "video", "audio": "audio", "transition_video": "transitions", "transition_audio": "transitions",
    "preset": "presets", "favorite_item": "favorites", "generic_item": "fxpalette",
}


def action_key(action: dict) -> str:
    return json.dumps(action, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def build_shortcut_catalog(services) -> tuple[list[dict], dict[str, dict]]:
    """Every shortcut-capable action -- today's editor's catalog -- and the saved assignments by
    action key. Project items are left out, along with saved shortcuts that point at one; a saved
    shortcut whose action is no longer offered (a deleted alias, say) stays, under "custom"."""
    catalog: dict[str, dict] = {}
    excluded: set[str] = set()

    def add(name: str, category: str, action: dict, description: str = "") -> None:
        key = action_key(action)
        if key not in catalog:
            catalog[key] = {"key": key, "name": name, "category": category, "action": action,
                            "description": description}

    translate = services.translate
    add(translate("shortcut_action_open_palette"), "fxpalette", {"type": "open_search", "query": ""})
    add(translate("shortcut_action_nest"), "fxpalette", {"type": "nest"})
    add(translate("label_select_group"), "labels", {"type": "select_label_group"})
    for label in services.premiere_labels():
        add(str(label["name"]), "labels", {"type": "label", "labelIndex": int(label["labelIndex"])})
    for alias in services.alias_entries():
        add(alias["alias"], "aliases", {"type": "apply_search", "query": alias["alias"]},
            translate("shortcuts_alias_target", target=alias["target"]))
    for item in services.catalog_items():
        item_type, name = str(item.get("type", "")), str(item.get("name") or "")
        if not name:
            continue
        if item_type == "project_item":
            excluded.add(action_key({"type": "apply_search", "query": name}))
        elif item_type in ITEM_TYPE_CATEGORIES:
            add(name, ITEM_TYPE_CATEGORIES[item_type], {"type": "apply_search", "query": name},
                str(item.get("category", "")))

    assignments: dict[str, dict] = {}
    for entry in services.hotkey_entries():
        action = entry.get("action")
        if not isinstance(action, dict):
            continue
        key = action_key(action)
        if key in excluded and key not in catalog:
            continue
        assignments[key] = {
            "name": str(entry.get("name") or ""),
            "shortcut": str(entry.get("shortcut") or ""),
            "enabled": entry.get("enabled", True) is not False,
            "requiresPremiereFocus": bool(entry.get("requiresPremiereFocus", True)),
            "action": dict(action),
        }
        add(str(entry.get("name") or key), "custom", dict(action))
    return list(catalog.values()), assignments


class DictListModel(QtCore.QAbstractListModel):
    """Rows as plain dicts for a QML list; `key_role` identifies a row for in-place updates."""

    def __init__(self, roles: tuple[str, ...], key_role: str, parent=None):
        super().__init__(parent)
        self._roles = roles
        self._key_role = key_role
        self._role_ids = {QtCore.Qt.ItemDataRole.UserRole + 1 + index: name for index, name in enumerate(roles)}
        self._rows: list[dict] = []
        self._index_by_key: dict = {}

    def rowCount(self, parent=QtCore.QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        name = self._role_ids.get(role)
        return self._rows[index.row()][name] if name else None

    def roleNames(self) -> dict:
        return {role: name.encode() for role, name in self._role_ids.items()}

    def set_rows(self, rows: list[dict]) -> None:
        self.beginResetModel()
        # Copies: a view-model that edits its own dicts in place must still reach update_row's
        # comparison with the old values, or the view is never told.
        self._rows = [dict(row) for row in rows]
        self._index_by_key = {row[self._key_role]: index for index, row in enumerate(self._rows)}
        self.endResetModel()

    def update_row(self, row: dict) -> None:
        index = self._index_by_key.get(row[self._key_role])
        if index is not None and self._rows[index] != row:
            self._rows[index] = row
            model_index = self.index(index)
            self.dataChanged.emit(model_index, model_index)

    def rows(self) -> list[dict]:
        return [dict(row) for row in self._rows]


class ShortcutCatalogModel(DictListModel):
    """The visible command rows for the QML list; the view-model decides what they say."""

    def __init__(self, parent=None):
        super().__init__(("key", "name", "category", "shortcut", "assigned", "shortcutEnabled", "rowState",
                          "message"), "key", parent)


class ShortcutsViewModel(QtCore.QObject):
    """The Shortcuts section: every command, its shortcut, capture, and inline validation.

    A valid change is kept at once and written (plus re-registered) after a short delay, so a
    burst of edits costs one save and one reload. Problems stay on their row: invalid, reserved
    or duplicate combinations are not kept; a Premiere collision is kept with a warning; a
    combination Windows refuses is kept and marked until it changes.
    """

    SAVE_DELAY_MS = 300

    categoriesChanged = QtCore.Signal()
    categoryIndexChanged = QtCore.Signal()
    queryChanged = QtCore.Signal()
    capturingChanged = QtCore.Signal()
    summaryChanged = QtCore.Signal()

    def __init__(self, services: SettingsServices, parent=None, save_delay_ms: int = SAVE_DELAY_MS):
        super().__init__(parent)
        self._services = services
        self._model = ShortcutCatalogModel(self)
        self._catalog: list[dict] = []
        self._by_key: dict[str, dict] = {}
        self._assignments: dict[str, dict] = {}
        self._errors: dict[str, str] = {}
        self._refused: set[str] = set()
        self._premiere: dict = {}
        self._reserved: dict = {}
        self._categories: list[dict] = []
        self._category = ""
        self._query = ""
        self._capturing_key = ""
        self._save_pending = False
        self._save_timer = QtCore.QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(save_delay_ms)
        self._save_timer.timeout.connect(self.flush)
        self.refresh()

    # --- properties -----------------------------------------------------------------

    @QtCore.Property(QtCore.QObject, constant=True)
    def model(self):
        return self._model

    @QtCore.Property("QVariantList", notify=categoriesChanged)
    def categories(self) -> list:
        return [dict(entry) for entry in self._categories]

    @QtCore.Property(int, notify=categoryIndexChanged)
    def categoryIndex(self) -> int:
        codes = [entry["code"] for entry in self._categories]
        return codes.index(self._category) if self._category in codes else 0

    @QtCore.Property(str, notify=queryChanged)
    def query(self) -> str:
        return self._query

    @QtCore.Property(bool, notify=capturingChanged)
    def capturing(self) -> bool:
        return bool(self._capturing_key)

    @QtCore.Property(str, notify=capturingChanged)
    def capturingKey(self) -> str:
        return self._capturing_key

    @QtCore.Property(str, notify=summaryChanged)
    def summary(self) -> str:
        return self._services.translate("shortcuts_summary", count=len(self._catalog),
                                        assigned=len(self._assignments))

    @property
    def save_pending(self) -> bool:
        return self._save_pending

    # --- loading and filtering ------------------------------------------------------

    @QtCore.Slot()
    def refresh(self) -> None:
        """Rebuild from settings, the catalogs and Premiere's keyboard profile. A pending save is
        written first; the search and the category filter are kept."""
        self.flush()
        self._set_capturing("")
        services, translate, normalize = self._services, self._services.translate, self._services.normalize
        catalog, self._assignments = build_shortcut_catalog(services)
        for item in catalog:
            item["label"] = translate(f"shortcuts_cat_{item['category']}")
            item["search"] = normalize(f"{item['name']} {item['label']} {item['description']}")
        catalog.sort(key=lambda item: (normalize(item["label"]), normalize(item["name"])))
        self._catalog = catalog
        self._by_key = {item["key"]: item for item in catalog}
        self._errors = {}
        self._refused &= set(self._assignments)
        self._premiere = services.premiere_shortcut_conflicts()
        core = services.load_core_shortcuts()
        reserved: dict = {}
        palette_sc = str(core.get("paletteShortcut") or "").strip()
        quit_sc = str(core.get("quitShortcut") or "").strip()
        if palette_sc and services.parse_shortcut(palette_sc) is not None:
            reserved[services.parse_shortcut(palette_sc)] = translate("shortcuts_reserved_palette")
        if quit_sc and services.parse_shortcut(quit_sc) is not None:
            reserved[services.parse_shortcut(quit_sc)] = translate("shortcuts_reserved_quit")
        self._reserved = reserved
        labels: dict[str, str] = {}
        for item in catalog:
            labels.setdefault(item["category"], item["label"])
        self._categories = (
            [{"code": "", "label": translate("shortcuts_all_categories")}]
            + sorted(({"code": code, "label": label} for code, label in labels.items()),
                     key=lambda entry: normalize(entry["label"]))
            + [{"code": ASSIGNED_ONLY, "label": translate("shortcuts_assigned_only")}]
        )
        if self._category not in {entry["code"] for entry in self._categories}:
            self._category = ""
        self.categoriesChanged.emit()
        self.categoryIndexChanged.emit()
        self._rebuild_rows()
        self.summaryChanged.emit()

    @QtCore.Slot(str)
    def set_query(self, text: str) -> None:
        if text != self._query:
            self._query = text
            self.queryChanged.emit()
            self._rebuild_rows()

    @QtCore.Slot(str)
    def set_category(self, code: str) -> None:
        if code != self._category and code in {entry["code"] for entry in self._categories}:
            self._category = code
            self.categoryIndexChanged.emit()
            self._rebuild_rows()

    # --- capture --------------------------------------------------------------------

    @QtCore.Slot(str)
    def begin_capture(self, key: str) -> None:
        if key in self._by_key:
            self._errors.pop(key, None)
            self._set_capturing(key)

    @QtCore.Slot()
    def cancel_capture(self) -> None:
        self._set_capturing("")

    def handle_key(self, vk: int, *, ctrl: bool, alt: bool, shift: bool, win: bool) -> None:
        """One key press while capturing (from shortcut_keys.ShortcutKeyFilter)."""
        key = self._capturing_key
        if not key:
            return
        plain = not (ctrl or alt or shift or win)
        if plain and vk == VK_ESCAPE:
            self._set_capturing("")
        elif plain and vk in (VK_BACK, VK_DELETE):
            self._set_capturing("")
            self.clear_shortcut(key)
        elif vk not in MODIFIER_VKS:
            self._set_capturing("")
            self.assign(key, shortcut_text(vk, ctrl=ctrl, alt=alt, shift=shift, win=win) or "")

    def _set_capturing(self, key: str) -> None:
        previous = self._capturing_key
        if key == previous:
            return
        self._capturing_key = key
        self.capturingChanged.emit()
        for changed in (previous, key):
            if changed:
                self._refresh_row(changed)

    # --- changes --------------------------------------------------------------------

    @QtCore.Slot(str, str)
    def assign(self, key: str, shortcut: str) -> None:
        """Validate one combination; a problem shows on the row and nothing is kept."""
        item = self._by_key.get(key)
        if item is None:
            return
        translate, parse = self._services.translate, self._services.parse_shortcut
        self._errors.pop(key, None)
        parsed = parse(shortcut) if shortcut else None
        other = None
        if parsed is not None:
            other = next((existing for existing, assignment in self._assignments.items()
                          if existing != key and parse(assignment["shortcut"]) == parsed), None)
        if parsed is None:
            self._errors[key] = translate("shortcuts_invalid")
        elif parsed in self._reserved:
            self._errors[key] = translate("shortcuts_reserved", shortcut=shortcut, owner=self._reserved[parsed])
        elif other is not None:
            owner = self._by_key[other]["name"] if other in self._by_key else self._assignments[other]["name"]
            self._errors[key] = translate("shortcuts_duplicate", shortcut=shortcut, name=owner)
        else:
            previous = self._assignments.get(key)
            self._assignments[key] = {
                "name": item["name"],
                "shortcut": shortcut,
                "enabled": previous["enabled"] if previous else True,
                "requiresPremiereFocus": previous["requiresPremiereFocus"] if previous else True,
                "action": dict(item["action"]),
            }
            self._refused.discard(key)
            self._schedule_save()
        self._refresh_row(key)
        self.summaryChanged.emit()

    @QtCore.Slot(str)
    def clear_shortcut(self, key: str) -> None:
        self._errors.pop(key, None)
        self._refused.discard(key)
        if self._assignments.pop(key, None) is not None:
            self._schedule_save()
            self.summaryChanged.emit()
        self._refresh_row(key)

    @QtCore.Slot(str, bool)
    def set_enabled(self, key: str, on: bool) -> None:
        assignment = self._assignments.get(key)
        if assignment is not None and assignment["enabled"] != bool(on):
            assignment["enabled"] = bool(on)
            self._refused.discard(key)
            self._schedule_save()
            self._refresh_row(key)

    def _schedule_save(self) -> None:
        self._save_pending = True
        self._save_timer.start()

    def flush(self, register: bool = True) -> None:
        """Write the assignments now and, unless the app is quitting, re-register them."""
        if not self._save_pending:
            return
        self._save_timer.stop()
        self._save_pending = False
        order = list(self._assignments)
        self._services.save_hotkey_entries([dict(self._assignments[key]) for key in order])
        if not register:
            return
        refused_positions = self._services.reload_hotkeys()
        previously_refused = self._refused
        self._refused = {order[index] for index in refused_positions if 0 <= index < len(order)}
        for key in previously_refused | self._refused:
            self._refresh_row(key)

    # --- rows -----------------------------------------------------------------------

    def _state(self, key: str) -> tuple[str, str]:
        if key in self._errors:
            return "error", self._errors[key]
        if key in self._refused:
            return "error", self._services.translate("shortcuts_register_failed")
        assignment = self._assignments.get(key)
        if assignment and assignment["enabled"]:
            commands = self._premiere.get(self._services.parse_shortcut(assignment["shortcut"]), ())
            if commands:
                return "warning", self._services.translate("shortcuts_premiere_conflict",
                                                           commands=", ".join(commands[:2]))
        return "", ""

    def _row(self, item: dict) -> dict:
        assignment = self._assignments.get(item["key"])
        state, message = self._state(item["key"])
        return {
            "key": item["key"], "name": item["name"], "category": item["label"],
            "shortcut": assignment["shortcut"] if assignment else "",
            "assigned": assignment is not None,
            "shortcutEnabled": bool(assignment and assignment["enabled"]),
            "rowState": state, "message": message,
        }

    def _matches(self, item: dict, tokens: list[str]) -> bool:
        if tokens and not all(token in item["search"] for token in tokens):
            return False
        if self._category == ASSIGNED_ONLY:
            return item["key"] in self._assignments
        return not self._category or item["category"] == self._category

    def _rebuild_rows(self) -> None:
        tokens = self._services.normalize(self._query).split()
        self._model.set_rows([self._row(item) for item in self._catalog if self._matches(item, tokens)])

    def _refresh_row(self, key: str) -> None:
        item = self._by_key.get(key)
        if item is not None:
            self._model.update_row(self._row(item))


# --- Aliases ----------------------------------------------------------------------------

ALIAS_KINDS = ("all", "actions", "labels", "video_effects", "audio_effects", "transitions", "presets",
               "favorites", "generic_items")


class AliasesViewModel(QtCore.QObject):
    """The Aliases section: short names for search queries, edited in place and saved as you go.

    Every change is checked a moment later, so a burst of typing costs one pass: alias and target
    both filled, no duplicate alias, no cycle. Rows that pass are written; a row with a problem
    stays here, marked red, and is not saved until it is fixed. A target the search can't find
    right now is marked amber but kept -- the catalog may just be incomplete.
    """

    SAVE_DELAY_MS = 400

    rowAdded = QtCore.Signal(int)
    saved = QtCore.Signal()
    summaryChanged = QtCore.Signal()
    pickerChanged = QtCore.Signal()
    pickerFilterChanged = QtCore.Signal()
    kindsChanged = QtCore.Signal()

    def __init__(self, services: SettingsServices, parent=None, save_delay_ms: int = SAVE_DELAY_MS):
        super().__init__(parent)
        self._services = services
        self._model = DictListModel(("rowId", "alias", "target", "rowState", "message"), "rowId", self)
        self._targets_model = DictListModel(("name", "category", "query"), "query", self)
        self._rows: list[dict] = []
        self._next_id = 1
        self._saved: list[dict] = []
        self._targets: list[dict] = []
        self._kinds: list[dict] = []
        self._picker_row = 0
        self._picker_query = ""
        self._picker_kind = "all"
        self._save_pending = False
        self._save_timer = QtCore.QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(save_delay_ms)
        self._save_timer.timeout.connect(self.flush)
        for entry in services.alias_entries():
            self._rows.append(self._new_row(entry["alias"], entry["target"]))
        self._saved = self._entries(self._rows)
        self._model.set_rows(self._rows)
        self.refresh_targets()

    # --- properties -----------------------------------------------------------------

    @QtCore.Property(QtCore.QObject, constant=True)
    def model(self):
        return self._model

    @QtCore.Property(QtCore.QObject, constant=True)
    def targets(self):
        return self._targets_model

    @QtCore.Property(str, notify=summaryChanged)
    def summary(self) -> str:
        count = sum(1 for row in self._rows if row["alias"].strip() or row["target"].strip())
        return self._services.translate("aliases_summary", count=count)

    @QtCore.Property(bool, notify=pickerChanged)
    def pickerOpen(self) -> bool:
        return bool(self._picker_row)

    @QtCore.Property(int, notify=pickerChanged)
    def pickerRowId(self) -> int:
        return self._picker_row

    @QtCore.Property("QVariantList", notify=kindsChanged)
    def kinds(self) -> list:
        return [dict(entry) for entry in self._kinds]

    @QtCore.Property(int, notify=pickerFilterChanged)
    def kindIndex(self) -> int:
        return ALIAS_KINDS.index(self._picker_kind)

    @property
    def save_pending(self) -> bool:
        return self._save_pending

    # --- rows -----------------------------------------------------------------------

    def _new_row(self, alias: str = "", target: str = "") -> dict:
        row = {"rowId": self._next_id, "alias": alias, "target": target, "rowState": "", "message": ""}
        self._next_id += 1
        return row

    @staticmethod
    def _entries(rows: list[dict]) -> list[dict]:
        return [{"alias": row["alias"].strip(), "target": row["target"].strip()} for row in rows]

    def _find(self, row_id: int) -> dict | None:
        return next((row for row in self._rows if row["rowId"] == row_id), None)

    @QtCore.Slot(result=int)
    def add_alias(self) -> int:
        row = self._new_row()
        self._rows.append(row)
        self._model.set_rows(self._rows)
        self.summaryChanged.emit()
        self.rowAdded.emit(row["rowId"])
        return row["rowId"]

    @QtCore.Slot(int, str)
    def set_alias(self, row_id: int, text: str) -> None:
        self._edit(row_id, "alias", text)

    @QtCore.Slot(int, str)
    def set_target(self, row_id: int, query: str) -> None:
        self._edit(row_id, "target", query)

    def _edit(self, row_id: int, field: str, value: str) -> None:
        row = self._find(row_id)
        if row is None or row[field] == value:
            return
        row[field] = value
        self._model.update_row(dict(row))
        self.summaryChanged.emit()
        self._schedule_save()

    @QtCore.Slot(int)
    def remove(self, row_id: int) -> None:
        self._rows = [row for row in self._rows if row["rowId"] != row_id]
        if self._picker_row == row_id:
            self.close_picker()
        self._model.set_rows(self._rows)
        self.summaryChanged.emit()
        self._schedule_save()

    def _schedule_save(self) -> None:
        self._save_pending = True
        self._save_timer.start()

    def flush(self) -> None:
        """Check every row, mark the problems, and write the rows that pass (when they changed)."""
        if not self._save_pending:
            return
        self._save_timer.stop()
        self._save_pending = False
        problems, warnings = self._validate()
        self._apply(problems, warnings)
        valid = self._entries([row for row in self._rows if row["rowId"] not in problems
                               and row["alias"].strip() and row["target"].strip()])
        if valid != self._saved:
            self._services.save_alias_entries(valid)
            self._saved = valid
            self.saved.emit()

    def _apply(self, problems: dict[int, str], warnings: dict[int, str]) -> None:
        for row in self._rows:
            if row["rowId"] in problems:
                row["rowState"], row["message"] = "error", problems[row["rowId"]]
            elif row["rowId"] in warnings:
                row["rowState"], row["message"] = "warning", warnings[row["rowId"]]
            else:
                row["rowState"], row["message"] = "", ""
            self._model.update_row(dict(row))

    def _validate(self) -> tuple[dict[int, str], dict[int, str]]:
        """Errors keep a row out of the settings; warnings do not. A target the search can't find
        is only a warning: the catalog may be incomplete (Premiere closed, the plugin not yet
        connected), and as an error it would delete a saved alias on the next unrelated edit."""
        translate, normalize = self._services.translate, self._services.normalize
        problems: dict[int, str] = {}
        filled = []
        for row in self._rows:
            alias, target = row["alias"].strip(), row["target"].strip()
            if not alias and not target:
                continue
            if not alias or not target:
                problems[row["rowId"]] = translate("aliases_required")
            else:
                filled.append(row)
        unique, seen = [], set()
        for row in filled:
            name = normalize(row["alias"])
            if name in seen:
                problems[row["rowId"]] = translate("aliases_duplicate", alias=row["alias"].strip())
            else:
                seen.add(name)
                unique.append(row)
        chain = {normalize(row["alias"]): normalize(row["target"]) for row in unique}
        for row in unique:
            current = normalize(row["alias"])
            visited = {current}
            while current in chain:
                current = chain[current]
                if current in visited:
                    problems[row["rowId"]] = translate("aliases_cycle")
                    break
                visited.add(current)
        entries = self._entries([row for row in unique if row["rowId"] not in problems])
        warnings: dict[int, str] = {}
        for row in unique:
            if row["rowId"] not in problems and not self._services.alias_target_exists(row["target"].strip(), entries):
                warnings[row["rowId"]] = translate("aliases_target_missing", target=row["target"].strip())
        return problems, warnings

    # --- the target picker ----------------------------------------------------------

    @QtCore.Slot()
    def refresh_targets(self) -> None:
        """Reload the pickable targets and re-check the rows (catalogs and language may have changed)."""
        translate = self._services.translate
        self._targets = self._services.alias_targets()
        self._kinds = [{"code": code, "label": translate(f"aliases_kind_{code}")} for code in ALIAS_KINDS]
        self.kindsChanged.emit()
        self._filter_targets()
        if any(row["alias"].strip() or row["target"].strip() for row in self._rows):
            self._apply(*self._validate())
        self.summaryChanged.emit()

    @QtCore.Slot(int)
    def open_picker(self, row_id: int) -> None:
        if self._find(row_id) is None:
            return
        self._picker_row = row_id
        self._picker_query, self._picker_kind = "", "all"
        self.pickerFilterChanged.emit()
        self._filter_targets()
        self.pickerChanged.emit()

    @QtCore.Slot()
    def close_picker(self) -> None:
        if self._picker_row:
            self._picker_row = 0
            self.pickerChanged.emit()

    @QtCore.Slot(str)
    def set_picker_query(self, text: str) -> None:
        if text != self._picker_query:
            self._picker_query = text
            self._filter_targets()

    @QtCore.Slot(str)
    def set_picker_kind(self, code: str) -> None:
        if code in ALIAS_KINDS and code != self._picker_kind:
            self._picker_kind = code
            self.pickerFilterChanged.emit()
            self._filter_targets()

    @QtCore.Slot(str)
    def pick(self, query: str) -> None:
        row_id = self._picker_row
        if not row_id:
            return
        self.close_picker()
        self.set_target(row_id, query)
        self.flush()

    def _filter_targets(self) -> None:
        normalize = self._services.normalize
        tokens = normalize(self._picker_query).split()
        rows = []
        for target in self._targets:
            if self._picker_kind != "all" and target.get("kind") != self._picker_kind:
                continue
            haystack = normalize(f"{target['name']} {target['category']}")
            if all(token in haystack for token in tokens):
                rows.append({"name": target["name"], "category": target["category"], "query": target["query"]})
        self._targets_model.set_rows(rows)


# --- Combos -----------------------------------------------------------------------------

class CombosViewModel(QtCore.QObject):
    """Manage user-defined Action Stacks (Combos) with a searchable step picker."""

    changed = QtCore.Signal()
    saved = QtCore.Signal()
    pickerChanged = QtCore.Signal()
    pickerFilterChanged = QtCore.Signal()

    def __init__(self, services: SettingsServices, parent=None):
        super().__init__(parent)
        self._services = services
        self._combos: list[dict] = []
        self._targets: list[dict] = []
        self._targets_model = DictListModel(("name", "category", "type", "stepIndex"), "stepIndex", self)
        self._picker_combo_id = ""
        self._picker_query = ""
        self._picker_kind = "all"
        self._next_id = 1
        self.refresh()

    @QtCore.Property("QVariantList", notify=changed)
    def combos(self) -> list[dict]:
        return [
            {
                "id": c["id"],
                "name": c["name"],
                "steps": [dict(s) for s in c["steps"]],
                "stepCount": len(c["steps"]),
            }
            for c in self._combos
        ]

    @QtCore.Property(int, notify=changed)
    def count(self) -> int:
        return len(self._combos)

    @QtCore.Property(bool, notify=pickerChanged)
    def pickerOpen(self) -> bool:
        return bool(self._picker_combo_id)

    @QtCore.Property(str, notify=pickerChanged)
    def pickerComboId(self) -> str:
        return self._picker_combo_id

    @QtCore.Property(QtCore.QObject, constant=True)
    def pickerModel(self):
        return self._targets_model

    @QtCore.Property(str, notify=pickerFilterChanged)
    def pickerKind(self) -> str:
        return self._picker_kind

    @QtCore.Property("QVariantList", constant=True)
    def pickerKinds(self) -> list:
        return [
            {"code": code, "labelKey": f"aliases_kind_{code}"}
            for code in ALIAS_KINDS
        ]

    @QtCore.Slot()
    def refresh(self) -> None:
        loader = getattr(self._services, "combo_entries", None)
        raw = loader() if callable(loader) else []
        self._combos = [
            {
                "id": str(c.get("id") or f"combo-{idx + 1}"),
                "name": str(c.get("name") or ""),
                "steps": [dict(s) for s in (c.get("steps") or [])],
            }
            for idx, c in enumerate(raw)
        ]
        self._next_id = len(self._combos) + 1
        self.refresh_targets()
        self.changed.emit()

    @QtCore.Slot()
    def refresh_targets(self) -> None:
        getter = getattr(self._services, "combo_step_targets", None)
        self._targets = list(getter()) if callable(getter) else []
        self._filter_targets()

    @QtCore.Slot(result=str)
    def add_combo(self) -> str:
        combo_id = f"combo-{self._next_id}"
        self._next_id += 1
        base = self._services.translate("combos_default_name")
        existing = {self._services.normalize(c["name"]) for c in self._combos}
        name = base
        suffix = 2
        while self._services.normalize(name) in existing:
            name = f"{base} {suffix}"
            suffix += 1
        self._combos.append({"id": combo_id, "name": name, "steps": []})
        self.changed.emit()
        self.open_picker(combo_id)
        return combo_id

    @QtCore.Slot(str, str)
    def rename_combo(self, combo_id: str, name: str) -> None:
        combo = self._find(combo_id)
        if combo is None:
            return
        clean = str(name or "").strip()
        if not clean or clean == combo["name"]:
            return
        combo["name"] = clean
        self._persist()

    @QtCore.Slot(str)
    def remove_combo(self, combo_id: str) -> None:
        before = len(self._combos)
        self._combos = [c for c in self._combos if c["id"] != combo_id]
        if len(self._combos) == before:
            return
        if self._picker_combo_id == combo_id:
            self.close_picker()
        self._persist()

    @QtCore.Slot(str, int, int)
    def move_step(self, combo_id: str, step_index: int, delta: int) -> None:
        combo = self._find(combo_id)
        if combo is None:
            return
        steps = combo["steps"]
        target = step_index + delta
        if not (0 <= step_index < len(steps) and 0 <= target < len(steps)):
            return
        steps[step_index], steps[target] = steps[target], steps[step_index]
        self._persist()

    @QtCore.Slot(str, int)
    def remove_step(self, combo_id: str, step_index: int) -> None:
        combo = self._find(combo_id)
        if combo is None or not (0 <= step_index < len(combo["steps"])):
            return
        combo["steps"].pop(step_index)
        self._persist()

    @QtCore.Slot(str)
    def open_picker(self, combo_id: str) -> None:
        self._picker_combo_id = combo_id
        self._picker_query = ""
        self._picker_kind = "all"
        self.refresh_targets()
        self.pickerFilterChanged.emit()
        self.pickerChanged.emit()

    @QtCore.Slot()
    def close_picker(self) -> None:
        if self._picker_combo_id:
            self._picker_combo_id = ""
            self.pickerChanged.emit()

    @QtCore.Slot(str)
    def set_picker_query(self, text: str) -> None:
        if text != self._picker_query:
            self._picker_query = text
            self._filter_targets()

    @QtCore.Slot(str)
    def set_picker_kind(self, code: str) -> None:
        if code in ALIAS_KINDS and code != self._picker_kind:
            self._picker_kind = code
            self.pickerFilterChanged.emit()
            self._filter_targets()

    @QtCore.Slot(int)
    def pick_step(self, target_index: int) -> None:
        combo = self._find(self._picker_combo_id)
        if combo is None or not (0 <= target_index < len(self._targets)):
            return
        payload = dict(self._targets[target_index]["payload"])
        combo["steps"].append(payload)
        self._persist()

    def _find(self, combo_id: str) -> dict | None:
        return next((c for c in self._combos if c["id"] == combo_id), None)

    def _persist(self) -> None:
        saver = getattr(self._services, "save_combo_entries", None)
        if callable(saver):
            valid = [c for c in self._combos if c["name"].strip() and c["steps"]]
            saver(valid)
        self.changed.emit()
        self.saved.emit()

    def _filter_targets(self) -> None:
        normalize = self._services.normalize
        tokens = normalize(self._picker_query).split()
        rows = []
        for idx, target in enumerate(self._targets):
            if self._picker_kind != "all" and target.get("kind") != self._picker_kind:
                continue
            haystack = normalize(f"{target['name']} {target['category']}")
            if all(tok in haystack for tok in tokens):
                rows.append({
                    "name": target["name"],
                    "category": target["category"],
                    "type": target["payload"].get("type", ""),
                    "stepIndex": idx,
                })
        self._targets_model.set_rows(rows)


# --- Diagnostics ------------------------------------------------------------------------

class DiagnosticsViewModel(QtCore.QObject):
    """The Diagnostics section: each health check as a row with its recommended action."""

    changed = QtCore.Signal()
    statusChanged = QtCore.Signal()
    sectionRequested = QtCore.Signal(str)

    def __init__(self, services: SettingsServices, parent=None):
        super().__init__(parent)
        self._services = services
        self._model = DictListModel(("key", "name", "healthy", "details", "recommendation", "action",
                                     "actionLabel", "note"), "key", self)
        self._notes: dict[str, str] = {}
        self._status = ""
        self._attention = 0
        self._log_path = ""
        self._kys_profile_path = ""
        self._kys_commands: list[dict] = []
        self._kys_backups: list[dict] = []
        self._kys_note = ""
        self.refresh()

    @QtCore.Property(QtCore.QObject, constant=True)
    def model(self):
        return self._model

    @QtCore.Property(str, notify=changed)
    def summary(self) -> str:
        if not self._attention:
            return self._services.translate("diag_summary_ok")
        return self._services.translate("diag_summary_attention", count=self._attention)

    @QtCore.Property(str, notify=statusChanged)
    def status(self) -> str:
        return self._status

    @QtCore.Property(str, notify=changed)
    def version(self) -> str:
        return self._services.translate("diag_version", version=self._services.app_version())

    @QtCore.Property(str, notify=changed)
    def logPath(self) -> str:
        return self._log_path

    @QtCore.Property(bool, notify=changed)
    def devBuild(self) -> bool:
        return bool(self._log_path)

    @QtCore.Property(str, notify=changed)
    def kysProfilePath(self) -> str:
        return self._kys_profile_path

    @QtCore.Property("QVariantList", notify=changed)
    def kysCommands(self) -> list[dict]:
        return [dict(row) for row in self._kys_commands]

    @QtCore.Property(int, notify=changed)
    def kysBoundCount(self) -> int:
        return sum(1 for row in self._kys_commands if row.get("bound"))

    @QtCore.Property(int, notify=changed)
    def kysTotalCount(self) -> int:
        return len(self._kys_commands)

    @QtCore.Property("QVariantList", notify=changed)
    def kysBackups(self) -> list[dict]:
        return [dict(row) for row in self._kys_backups]

    @QtCore.Property(str, notify=changed)
    def kysNote(self) -> str:
        return self._kys_note

    @QtCore.Slot()
    def refresh(self) -> None:
        translate = self._services.translate
        rows = []
        for check in self._services.diagnostics():
            action = check.get("action", "")
            rows.append({
                "key": check["key"], "name": check["name"], "healthy": bool(check["healthy"]),
                "details": check.get("details", ""), "recommendation": check.get("recommendation", ""),
                "action": action, "actionLabel": translate(f"diag_action_{action}") if action else "",
                "note": self._notes.get(check["key"], ""),
            })
        self._attention = sum(1 for row in rows if not row["healthy"])
        self._log_path = self._services.log_path()
        self._model.set_rows(rows)
        inspector = getattr(self._services, "kys_assistant_state", None)
        if callable(inspector):
            state = inspector() or {}
            self._kys_profile_path = str(state.get("profilePath") or "")
            self._kys_commands = list(state.get("commands") or [])
            self._kys_backups = list(state.get("backups") or [])
        self.changed.emit()

    @QtCore.Slot(str)
    def run_action(self, key: str) -> None:
        row = next((row for row in self._model.rows() if row["key"] == key), None)
        if row is None or not row["action"]:
            return
        if row["action"] == "edit_shortcuts":
            self.sectionRequested.emit("shortcuts")
            return
        if row["action"] == "import_preset_catalog":
            # Premiere's file picker blocks until the user picks; say so on the row first.
            self._notes[key] = self._services.translate("diag_waiting_file")
            self.refresh()
        self._notes[key] = self._services.run_diagnostic_action(row["action"])
        self.refresh()

    @QtCore.Slot()
    def configure_kys(self) -> None:
        self._kys_note = self._services.run_diagnostic_action("configure_premiere_bindings")
        self.refresh()

    @QtCore.Slot(str)
    def restore_kys_backup(self, backup_path: str) -> None:
        restorer = getattr(self._services, "restore_kys_backup", None)
        if not callable(restorer):
            return
        self._kys_note = restorer(backup_path)
        self.refresh()

    @QtCore.Slot()
    def reload_catalogs(self) -> None:
        connected = self._services.reload_catalogs()
        self._status = self._services.translate("diag_reload_requested" if connected else "diag_reload_offline")
        self.statusChanged.emit()
        self.refresh()

    @QtCore.Slot()
    def open_log(self) -> None:
        self._services.open_log()
