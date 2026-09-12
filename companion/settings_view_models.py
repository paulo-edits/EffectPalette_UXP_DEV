"""View-models for the app window's sections.

Pure Python QObjects: no QML, and no import of app.py. Every rule runs against an injected
SettingsServices (app.py supplies AppSettingsServices; the tests supply a fake), the same
pattern as the palette's QueryServices. Changes apply immediately -- there is no Save.
"""

from __future__ import annotations

from typing import Protocol

from PySide6 import QtCore

LANGUAGES = (("en", "English"), ("pt", "Português"))


class SettingsServices(Protocol):
    def current_language(self) -> str: ...
    def set_language(self, code: str) -> None: ...        # saves, then switches palette and tray live
    def load_preferences(self) -> dict: ...                # {"animations": bool, "reconstructEasing": bool}
    def save_preferences(self, *, animations: bool, reconstruct_easing: bool) -> None: ...
    def startup_enabled(self) -> bool: ...
    def set_startup_enabled(self, enabled: bool) -> bool: ...  # False when Windows refused
    def translate(self, key: str, **kwargs) -> str: ...


class GeneralSettingsViewModel(QtCore.QObject):
    languageChanged = QtCore.Signal()
    animationsChanged = QtCore.Signal()
    reconstructEasingChanged = QtCore.Signal()
    startWithWindowsChanged = QtCore.Signal()
    startupErrorChanged = QtCore.Signal()

    def __init__(self, services: SettingsServices, parent=None):
        super().__init__(parent)
        self._services = services
        self._language = ""
        self._animations = True
        self._reconstruct_easing = True
        self._start_with_windows = False
        self._startup_error = ""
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

    @QtCore.Property(bool, notify=animationsChanged)
    def animations(self) -> bool:
        return self._animations

    @QtCore.Property(bool, notify=reconstructEasingChanged)
    def reconstructEasing(self) -> bool:
        return self._reconstruct_easing

    @QtCore.Property(bool, notify=startWithWindowsChanged)
    def startWithWindows(self) -> bool:
        return self._start_with_windows

    @QtCore.Property(str, notify=startupErrorChanged)
    def startupError(self) -> str:
        return self._startup_error

    # --- commands -------------------------------------------------------------------

    @QtCore.Slot()
    def refresh(self) -> None:
        """Re-read everything; settings can change elsewhere (the tray's language menu)."""
        prefs = self._services.load_preferences()
        self._set("_language", self._services.current_language(), self.languageChanged)
        self._set("_animations", bool(prefs.get("animations", True)), self.animationsChanged)
        self._set("_reconstruct_easing", bool(prefs.get("reconstructEasing", True)),
                  self.reconstructEasingChanged)
        self._set("_start_with_windows", bool(self._services.startup_enabled()),
                  self.startWithWindowsChanged)

    @QtCore.Slot(str)
    def set_language(self, code: str) -> None:
        if code not in dict(LANGUAGES) or code == self._language:
            return
        self._services.set_language(code)
        self._set("_language", code, self.languageChanged)

    @QtCore.Slot(bool)
    def set_animations(self, on: bool) -> None:
        if bool(on) == self._animations:
            return
        self._services.save_preferences(animations=bool(on), reconstruct_easing=self._reconstruct_easing)
        self._set("_animations", bool(on), self.animationsChanged)

    @QtCore.Slot(bool)
    def set_reconstruct_easing(self, on: bool) -> None:
        if bool(on) == self._reconstruct_easing:
            return
        self._services.save_preferences(animations=self._animations, reconstruct_easing=bool(on))
        self._set("_reconstruct_easing", bool(on), self.reconstructEasingChanged)

    @QtCore.Slot(bool)
    def set_start_with_windows(self, on: bool) -> None:
        if bool(on) == self._start_with_windows:
            return
        allowed = self._services.set_startup_enabled(bool(on))
        state = bool(on) if allowed else bool(self._services.startup_enabled())
        self._set("_start_with_windows", state, self.startWithWindowsChanged)
        error = "" if allowed else self._services.translate("settings_startup_failed")
        self._set("_startup_error", error, self.startupErrorChanged)

    def _set(self, attribute: str, value, signal) -> None:
        if getattr(self, attribute) != value:
            setattr(self, attribute, value)
            signal.emit()
