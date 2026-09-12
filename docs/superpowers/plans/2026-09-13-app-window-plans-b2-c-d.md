# App window, Plans B2, C and D — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix what the user's host test of the Shortcuts section found (B2), then build the Aliases section (C) and the Diagnostics section and switch the tray over to the app window, deleting the old dialogs (D).

**Architecture:** Same as Plans A and B: a pure-Python view-model per section in `settings_view_models.py` over the injected `SettingsServices` (`AppSettingsServices` in `app.py`), QML in `companion/qml/` on the shared `Theme`, headless tests against `FakeSettingsServices`. Two new modules: `premiere_names.py` (Premiere's own names for its shortcut command IDs) and the Win32 foreground watch inside `HotkeyListener`.

**Tech Stack:** PySide6 6.11.1, Python 3.14, `unittest` with offscreen Qt, Win32 via `ctypes`.

**Spec:** `docs/superpowers/specs/2026-09-12-app-window-design.md` (sections Shortcuts, Aliases, Diagnostics, Removed, Build order 5–7).

## User feedback this plan answers (host test, 2026-09-13)

1. "I need to be able to REMOVE a shortcut" — only Backspace-while-capturing did it, which nobody finds. → a visible remove button on every assigned row.
2. "If I put S to a keyboard shortcut, I can't use the S key ANYWHERE ON MY PC" — `RegisterHotKey` is system-wide, although custom shortcuts only act while Premiere is in front. → custom shortcuts that require Premiere focus (every one the section creates) are registered only while a Premiere window is the foreground window, and released as soon as another window comes to the front. Built-ins (Ctrl+Space, Ctrl+Q) stay as they are.
3. "Instead of cmd.sequence.snap, just show the proper name" — the `.kys` profile only stores command IDs. Premiere's menu scripts (`Settings/EveScripts/**/*.eve`) pair a menu command's ID with a string key and English default (`menu(text:'$$$/Premiere/Menu/MainMenu/Sequence/Snap=&Snap in Timeline', idName:'cmd.sequence.snap')`), and `Dictionaries/<locale>/zdictionary_PPRO_<locale>.dat` (UTF-8 with BOM) translates the key. Measured on the user's profile (Premiere 26.0): 147 of 335 bound commands (44%) get Premiere's own label this way, in English and Portuguese; commands in no menu (panel navigation, multicam cameras, monitor zoom) have no ID→name link on disk and get a readable form of their ID ("Multicam › Choose Camera 1"). The install folder comes from `HKLM\SOFTWARE\Adobe\Premiere Pro\<version>\SequencePresetsPath` (its grandparent), else `Program Files\Adobe\Adobe Premiere Pro*`.

## Global Constraints

- Apply immediately; problems inline on the row; no Save/Cancel, no blocking pop-ups.
- Every string through `tr` / `i18n.t` + `i18n.retranslate`, en and pt.
- Tests never write the user's real settings or log (`save_*` mocked in boot tests; fakes elsewhere).
- Settings path unchanged; the plugin side untouched.
- Never commit `.gitattributes`, `companion/data/uxp_*.json`, `premiere_shortcut_configuration.log`, `fxpalette.log`.
- Commit messages end with `Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>`.
- `app.py` has CRLF line endings: exact-match replacement scripts that keep them.
- Nothing is called done until the user's own test in Premiere.

---

## Part 1 — Plan B2: Shortcuts fixes

### Task 1: A remove button on assigned rows

**Files:** Create `companion/qml/IconButton.qml`; modify `companion/qml/ShortcutRow.qml`, `companion/app.py` (string); test `companion/tests/test_app_window_qml.py`.

**Interfaces:** Produces `IconButton` (`glyph: "remove"`, `tip`, `signal clicked()`) — reused by the Aliases rows and the target panel; row objectName `removeButton`.

- [ ] **Step 1: Failing test** — append to `ShortcutsSectionTests`:

```python
    def test_the_remove_button_clears_the_shortcut(self):
        self._open()
        self._search("sharpen")
        key = self._row("Gaussian Blur").property("key")
        self.assertFalse(self._find_in(self._row("Gaussian Blur"), "removeButton").isVisible())
        self.shortcuts.assign(key, "F13")
        self._settle(0.05)
        self._click_in(self._row("Gaussian Blur"), "removeButton")
        self.assertFalse(self._row("Gaussian Blur").property("assigned"))
        self.assertTrue(self.shortcuts.save_pending)
```

Run `python -m unittest test_app_window_qml` → the new test errors (`removeButton` not found).

- [ ] **Step 2: `companion/qml/IconButton.qml`**

```qml
import QtQuick
import "."

// A small borderless button with a drawn glyph ("remove" is an x). Only hover gives it a surface.
Rectangle {
    id: button
    property string glyph: "remove"
    property string tip: ""
    signal clicked()

    width: 24; height: 24
    radius: Theme.radiusSm
    color: area.containsMouse ? Theme.surfaceOverlay : "transparent"
    Accessible.role: Accessible.Button
    Accessible.name: tip

    Canvas {
        anchors.centerIn: parent
        width: 10; height: 10
        property color ink: area.containsMouse ? Theme.danger : Theme.textMuted
        onInkChanged: requestPaint()
        onPaint: {
            const c = getContext("2d")
            c.reset()
            c.strokeStyle = "" + ink
            c.lineWidth = 1.5
            c.lineCap = "round"
            if (button.glyph === "remove") {
                c.beginPath(); c.moveTo(1, 1); c.lineTo(9, 9); c.moveTo(9, 1); c.lineTo(1, 9); c.stroke()
            }
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
}
```

- [ ] **Step 3: The row** — in `ShortcutRow.qml`, append inside the `trailing` Row, after the switch's `Item`:

```qml
        Item {
            width: 24; height: 24
            anchors.verticalCenter: parent.verticalCenter
            IconButton {
                objectName: "removeButton"
                visible: row.assigned
                tip: i18n.t("shortcuts_remove") + i18n.retranslate
                onClicked: shortcuts.clear_shortcut(row.key)
            }
        }
```

`app.py` string after `"shortcuts_press_keys"`: `"shortcuts_remove": {"en": "Remove shortcut", "pt": "Remover atalho"},`.

- [ ] **Step 4:** `python -m unittest test_app_window_qml` → OK. Commit `feat(shortcuts): a remove button on every assigned row`.

### Task 2: Premiere-only shortcuts are held only while Premiere is in front

**Files:** Modify `companion/app.py` (constants near `PREMIERE_PROCESS_NAMES`, helpers after `native_window_process_id`, `HotkeyListener`); test `companion/tests/test_app.py`.

**Interfaces:** Produces `native_process_image_name(pid) -> str | None`, `is_premiere_process_name(name) -> bool`, `window_is_premiere(hwnd) -> bool`; `HotkeyListener._premiere_only(spec)`, `_probe_native_hotkey(user32, spec) -> bool`, `_arm_premiere_shortcuts(user32, armed)`, `_watch_foreground(user32)`. `failed_custom_entry_indexes()` keeps its meaning (from the probe).

- [ ] **Step 1: Failing tests** — append to `test_app.py`:

```python
class FakeHotkeyUser32:
    def __init__(self, refused=()):
        self.refused = set(refused)
        self.held = set()

    def RegisterHotKey(self, hwnd, hotkey_id, modifiers, vk):
        if hotkey_id in self.refused or hotkey_id in self.held:
            return 0
        self.held.add(hotkey_id)
        return 1

    def UnregisterHotKey(self, hwnd, hotkey_id):
        self.held.discard(hotkey_id)
        return 1


class PremiereOnlyShortcutTests(unittest.TestCase):
    """A custom shortcut that acts only in Premiere must not take its keys from every other app."""

    def setUp(self):
        from unittest import mock
        with mock.patch.object(app, "load_custom_hotkey_specs", return_value=[
            app.HotkeySpec(100, "s", app.MOD_NOREPEAT, 0x53, True, "custom_action"),
            app.HotkeySpec(101, "f13", app.MOD_NOREPEAT, 0x7C, True, "custom_action"),
            app.HotkeySpec(102, "everywhere", app.MOD_NOREPEAT, 0x7D, False, "custom_action"),
        ]):
            self.listener = app.HotkeyListener(palette=None)
        self.user32 = FakeHotkeyUser32(refused={101})

    def _start(self):
        for spec in self.listener._specs:
            if self.listener._premiere_only(spec):
                self.listener._probe_native_hotkey(self.user32, spec)
            else:
                self.listener._register_native_hotkey(self.user32, spec)

    def test_premiere_only_shortcuts_are_probed_then_released(self):
        self._start()
        self.assertEqual(self.user32.held, {1, 3, 102})
        self.assertEqual(self.listener.failed_custom_entry_indexes(), (1,))

    def test_they_are_held_only_while_premiere_is_in_front(self):
        self._start()
        self.listener._arm_premiere_shortcuts(self.user32, True)
        self.assertEqual(self.user32.held, {1, 3, 100, 102})  # 101 was refused: never armed
        self.listener._arm_premiere_shortcuts(self.user32, False)
        self.assertEqual(self.user32.held, {1, 3, 102})

    def test_premiere_process_names(self):
        self.assertTrue(app.is_premiere_process_name("Adobe Premiere Pro.exe"))
        self.assertTrue(app.is_premiere_process_name("adobe premiere pro.exe"))
        self.assertFalse(app.is_premiere_process_name("chrome.exe"))
        self.assertFalse(app.is_premiere_process_name(None))
```

Run → errors (`_premiere_only` missing).

- [ ] **Step 2: Implement** (exact-match edits, CRLF kept):
  - After `PREMIERE_PROCESS_NAMES = (...)` add `PROCESS_QUERY_LIMITED_INFORMATION = 0x1000`, `EVENT_SYSTEM_FOREGROUND = 0x0003`, `WINEVENT_OUTOFCONTEXT = 0x0000`.
  - After `native_window_process_id`:

```python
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
```

  - `HotkeyListener.__init__`: add `self._foreground_hook = None` and `self._foreground_proc = None`.
  - `HotkeyListener`, after `_register_native_hotkey`:

```python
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
```

  - In `_run_native_hotkey_loop`, replace

```python
            for spec in self._specs:
                self._register_native_hotkey(user32, spec)
```

with

```python
            for spec in self._specs:
                if self._premiere_only(spec):
                    self._probe_native_hotkey(user32, spec)
                else:
                    self._register_native_hotkey(user32, spec)
            self._watch_foreground(user32)
```

  and in its `finally`, first thing inside `if user32 is not None:`

```python
                if self._foreground_hook:
                    try:
                        user32.UnhookWinEvent(self._foreground_hook)
                    except Exception:
                        pass
                    self._foreground_hook = None
```

- [ ] **Step 3:** `python -m unittest test_app` → OK. Commit `fix(shortcuts): hold Premiere-only shortcuts only while Premiere is in front`.

### Task 3: Premiere's own names for its commands

**Files:** Create `companion/premiere_names.py`, `companion/tests/test_premiere_names.py`; modify `companion/app.py` (import; `AppSettingsServices.premiere_shortcut_conflicts`); test `companion/tests/test_app.py`.

**Interfaces:** Produces `premiere_names.find_install_dir()`, `read_menu_labels(install)`, `read_dictionary(install, locale)`, `clean_label(text)`, `humanize_command_id(command_id)`, `PremiereCommandNames(install, language).name(command_id)`, `command_names(language)` (cached).

- [ ] **Step 1: Failing tests** — `companion/tests/test_premiere_names.py`:

```python
"""Premiere's own display names for shortcut command IDs, against a fake install folder."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from premiere_names import PremiereCommandNames, clean_label, humanize_command_id

MENU = (
    "menu(text:'$$$/Premiere/Menu/MainMenu/Sequence/Snap=&Snap in Timeline', idName:'cmd.sequence.snap');\n"
    "menu(text:'$$$/Premiere/Menu/MainMenu/Clip/Nest=&Nest...', idName:'cmd.clip.nestify');\n"
    "menu(text:'$$$/Premiere/Menu/MainMenu/Captions/Add=Add Caption#{comment}menu note', idName:'cmd.caption.add');\n"
)


class PremiereNamesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.install = Path(self.tmp.name)
        menus = self.install / "Settings" / "EveScripts" / "Menus"
        menus.mkdir(parents=True)
        (menus / "PremierePro_MainMenu.eve").write_text(MENU, encoding="utf-8")
        for locale, snap in (("en_US", "&Snap in Timeline"), ("pt_BR", "&Instantâneo na linha de tempo")):
            folder = self.install / "Dictionaries" / locale
            folder.mkdir(parents=True)
            (folder / f"zdictionary_PPRO_{locale}.dat").write_text(
                f'"$$$/Premiere/Menu/MainMenu/Sequence/Snap={snap}"\n', encoding="utf-8-sig")

    def tearDown(self):
        self.tmp.cleanup()

    def test_menu_commands_use_premieres_own_label(self):
        names = PremiereCommandNames(self.install, "en")
        self.assertEqual(names.name("cmd.sequence.snap"), "Snap in Timeline")
        self.assertEqual(names.name("cmd.clip.nestify"), "Nest")  # no dictionary entry: the menu's default
        self.assertEqual(names.name("cmd.caption.add"), "Add Caption")

    def test_labels_follow_the_language(self):
        names = PremiereCommandNames(self.install, "pt")
        self.assertEqual(names.name("cmd.sequence.snap"), "Instantâneo na linha de tempo")

    def test_commands_in_no_menu_get_a_readable_id(self):
        names = PremiereCommandNames(self.install, "en")
        self.assertEqual(names.name("cmd.multicam.choose.camera.1"), "Multicam › Choose Camera 1")

    def test_no_install_falls_back_to_readable_ids(self):
        self.assertEqual(PremiereCommandNames(None, "en").name("cmd.sequence.snap"), "Sequence › Snap")

    def test_clean_label(self):
        self.assertEqual(clean_label("&Snap in Timeline"), "Snap in Timeline")
        self.assertEqual(clean_label("Add Caption#{comment}menu note"), "Add Caption")
        self.assertEqual(clean_label("Aninhar…"), "Aninhar")
        self.assertEqual(clean_label("Cut && Paste"), "Cut & Paste")

    def test_humanize_command_id(self):
        self.assertEqual(humanize_command_id("cmd.project.zoom.in"), "Project › Zoom In")
        self.assertEqual(humanize_command_id("cmd.export"), "Export")


if __name__ == "__main__":
    unittest.main()
```

and append to `test_app.py`:

```python
class PremiereConflictNamesTests(unittest.TestCase):
    def test_conflicts_carry_premieres_names(self):
        from unittest import mock

        class FakeNames:
            def name(self, command):
                return {"cmd.sequence.snap": "Snap in Timeline"}.get(command, command)

        conflicts = {(1, 83): ("cmd.sequence.snap", "cmd.sequence.snap")}
        with mock.patch.object(app, "load_premiere_shortcut_conflicts", return_value=conflicts), \
             mock.patch.object(app.premiere_names, "command_names", return_value=FakeNames()):
            self.assertEqual(app.AppSettingsServices(None).premiere_shortcut_conflicts(),
                             {(1, 83): ("Snap in Timeline",)})
```

Run → `ModuleNotFoundError: premiere_names`.

- [ ] **Step 2: `companion/premiere_names.py`**

```python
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
    return next((path for path in candidates if (path / "Settings" / "EveScripts").is_dir()), None)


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
```

- [ ] **Step 3: Wire it** — `app.py`: `import premiere_names` beside `import shortcut_keys`; `AppSettingsServices.premiere_shortcut_conflicts` becomes

```python
    def premiere_shortcut_conflicts(self) -> dict:
        """Premiere's shortcuts by combination, named as Premiere names them (not cmd.* IDs)."""
        names = premiere_names.command_names(CURRENT_LANGUAGE)
        return {combination: tuple(dict.fromkeys(names.name(command) for command in commands))
                for combination, commands in load_premiere_shortcut_conflicts().items()}
```

- [ ] **Step 4:** `python -m unittest test_premiere_names test_app` → OK; pyflakes; `npm run validate`. Commit `fix(shortcuts): name Premiere's colliding commands as Premiere does`.

---

## Part 2 — Plan C: the Aliases section

Decision made while building (found by the Aliases boot test): a target the search can't find
*right now* is an amber warning and the alias is still saved. As an error it kept the row out of
the settings, so with an incomplete catalog (Premiere closed, the plugin not yet connected) the
next unrelated edit would have deleted every saved alias pointing at a missing target. Missing
alias or target, duplicates and cycles stay errors (red, not saved).

### Task 4: `DictListModel`, services and the Aliases view-model

**Files:** Modify `companion/settings_view_models.py`; test `companion/tests/test_settings_view_models.py`.

**Interfaces:**
- `DictListModel(roles: tuple[str, ...], key_role: str, parent=None)` with `set_rows`, `update_row`, `rows`; `ShortcutCatalogModel` becomes a subclass (same roles, key `key`).
- `SettingsServices` gains `save_alias_entries(entries)`, `alias_target_exists(target, entries) -> bool`, `alias_targets() -> list[dict]` (`name`, `category`, `query`, `kind`).
- `ALIAS_KINDS`; `AliasesViewModel(services, parent=None, save_delay_ms=400)`: Qt properties `model` (roles `rowId, alias, target, rowState, message`), `targets` (roles `name, category, query`), `summary`, `pickerOpen`, `pickerRowId`, `kinds`, `kindIndex`; signals `rowAdded(int)`, `saved()`; slots `add_alias() -> int`, `set_alias(int, str)`, `set_target(int, str)`, `remove(int)`, `open_picker(int)`, `close_picker()`, `set_picker_query(str)`, `set_picker_kind(str)`, `pick(str)`, `refresh_targets()`; methods `flush()`, Python property `save_pending`.

- [ ] **Step 1: Failing tests** — `FakeSettingsServices` gains:

```python
    def save_alias_entries(self, entries):
        self.calls.append(("save_alias_entries", [(entry["alias"], entry["target"]) for entry in entries]))
        self.aliases = [dict(entry) for entry in entries]

    def alias_target_exists(self, target, entries):
        chain = {self.normalize(entry["alias"]): entry["target"] for entry in entries}
        resolved, seen = target, set()
        while self.normalize(resolved) in chain and self.normalize(resolved) not in seen:
            seen.add(self.normalize(resolved))
            resolved = chain[self.normalize(resolved)]
        known = {self.normalize(item["name"]) for item in self.items if item["type"] != "project_item"}
        return self.normalize(resolved) in known

    def alias_targets(self):
        kinds = {"video": "video_effects", "audio": "audio_effects", "transition_video": "transitions",
                 "preset": "presets"}
        return [{"name": item["name"], "category": item.get("category", ""), "query": item["name"],
                 "kind": kinds[item["type"]]} for item in self.items if item["type"] in kinds]
```

and the import line adds `AliasesViewModel`. Append:

```python
class AliasesViewModelTests(unittest.TestCase):
    def setUp(self):
        self.services = FakeSettingsServices()
        self.vm = AliasesViewModel(self.services)
        self.saved = []
        self.vm.saved.connect(lambda: self.saved.append(True))

    def rows(self):
        return self.vm.model.rows()

    def row(self, row_id):
        return next(row for row in self.rows() if row["rowId"] == row_id)

    def add(self, alias, target):
        row_id = self.vm.add_alias()
        self.vm.set_alias(row_id, alias)
        self.vm.set_target(row_id, target)
        return row_id

    def test_loads_the_saved_aliases(self):
        self.assertEqual([(r["alias"], r["target"], r["rowState"]) for r in self.rows()],
                         [("gb", "Gaussian Blur", "")])
        self.assertEqual(self.vm.summary, "aliases_summary|count=1")

    def test_a_new_alias_is_saved_after_the_delay(self):
        self.add("cd", "Cross Dissolve")
        self.assertEqual(self.services.calls, [])
        self.assertTrue(self.vm.save_pending)
        self.vm.flush()
        self.assertEqual(self.services.calls,
                         [("save_alias_entries", [("gb", "Gaussian Blur"), ("cd", "Cross Dissolve")])])
        self.assertEqual(self.saved, [True])

    def test_a_blank_new_row_is_not_an_error_and_not_saved(self):
        row_id = self.vm.add_alias()
        self.vm.flush()
        self.assertEqual(self.row(row_id)["rowState"], "")
        self.assertEqual(self.services.calls, [])

    def test_an_incomplete_row_is_marked_and_not_saved(self):
        row_id = self.vm.add_alias()
        self.vm.set_alias(row_id, "x")
        self.vm.flush()
        self.assertEqual((self.row(row_id)["rowState"], self.row(row_id)["message"]), ("error", "aliases_required"))
        self.assertEqual(self.services.calls, [])

    def test_a_duplicate_alias_is_marked(self):
        row_id = self.add("GB", "DeNoise")
        self.vm.flush()
        self.assertEqual(self.row(row_id)["message"], "aliases_duplicate|alias=GB")
        self.assertEqual(self.rows()[0]["rowState"], "")
        self.assertEqual(self.services.calls, [])

    def test_a_cycle_is_marked(self):
        first, second = self.add("aa", "bb"), self.add("bb", "aa")
        self.vm.flush()
        self.assertEqual(self.row(first)["message"], "aliases_cycle")
        self.assertEqual(self.row(second)["message"], "aliases_cycle")

    def test_a_target_the_search_cannot_find_is_a_warning_and_still_saved(self):
        row_id = self.add("zz", "Nothing Here")
        self.vm.flush()
        self.assertEqual((self.row(row_id)["rowState"], self.row(row_id)["message"]),
                         ("warning", "aliases_target_missing|target=Nothing Here"))
        self.assertEqual(self.services.calls,
                         [("save_alias_entries", [("gb", "Gaussian Blur"), ("zz", "Nothing Here")])])

    def test_a_saved_alias_whose_target_is_missing_survives_an_unrelated_edit(self):
        self.services.aliases = [{"alias": "gb", "target": "Gaussian Blur"}, {"alias": "old", "target": "Gone Effect"}]
        self.vm = AliasesViewModel(self.services)
        self.assertEqual(self.rows()[1]["rowState"], "warning")
        self.add("cd", "Cross Dissolve")
        self.vm.flush()
        self.assertEqual(self.services.calls, [("save_alias_entries", [
            ("gb", "Gaussian Blur"), ("old", "Gone Effect"), ("cd", "Cross Dissolve")])])

    def test_an_alias_of_an_alias_is_valid(self):
        self.add("g2", "gb")
        self.vm.flush()
        self.assertEqual(self.services.calls[0][1], [("gb", "Gaussian Blur"), ("g2", "gb")])

    def test_fixing_a_row_saves_it(self):
        row_id = self.vm.add_alias()
        self.vm.set_alias(row_id, "dn")
        self.vm.flush()
        self.assertEqual(self.services.calls, [])
        self.vm.set_target(row_id, "DeNoise")
        self.vm.flush()
        self.assertEqual(self.row(row_id)["rowState"], "")
        self.assertEqual(self.services.calls, [("save_alias_entries", [("gb", "Gaussian Blur"), ("dn", "DeNoise")])])

    def test_removing_saves(self):
        self.vm.remove(self.rows()[0]["rowId"])
        self.vm.flush()
        self.assertEqual(self.services.calls, [("save_alias_entries", [])])
        self.assertEqual(self.vm.summary, "aliases_summary|count=0")

    def test_the_picker_filters_and_picks(self):
        row_id = self.vm.add_alias()
        self.vm.set_alias(row_id, "cd")
        self.vm.open_picker(row_id)
        self.assertTrue(self.vm.pickerOpen)
        self.vm.set_picker_query("dissolve")
        self.assertEqual([t["name"] for t in self.vm.targets.rows()], ["Cross Dissolve"])
        self.vm.set_picker_query("")
        self.vm.set_picker_kind("audio_effects")
        self.assertEqual([t["name"] for t in self.vm.targets.rows()], ["DeNoise"])
        self.vm.pick("Cross Dissolve")
        self.assertFalse(self.vm.pickerOpen)
        self.assertEqual(self.row(row_id)["target"], "Cross Dissolve")
        self.assertEqual(self.services.calls[-1][0], "save_alias_entries")

    def test_opening_the_picker_resets_its_filter(self):
        self.vm.open_picker(self.rows()[0]["rowId"])
        self.vm.set_picker_kind("presets")
        self.vm.close_picker()
        self.vm.open_picker(self.rows()[0]["rowId"])
        self.assertEqual(self.vm.kindIndex, 0)
        self.assertEqual(len(self.vm.targets.rows()), 4)

    def test_an_invalid_row_survives_a_targets_refresh(self):
        row_id = self.add("x", "")
        self.vm.flush()
        self.vm.refresh_targets()
        self.assertEqual(self.row(row_id)["message"], "aliases_required")
```

Run → `ImportError: AliasesViewModel`.

- [ ] **Step 2: Implement** — in `settings_view_models.py`:
  - Replace `ShortcutCatalogModel` with a generic model plus a thin subclass:

```python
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
        # comparison with the old values, or the view is never told. (Found by the Aliases QML
        # test; guarded by test_edits_and_problems_reach_the_list_view.)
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
```

  - Protocol additions (after the Shortcuts block):

```python
    # Aliases
    def save_alias_entries(self, entries: list[dict]) -> None: ...
    def alias_target_exists(self, target: str, entries: list[dict]) -> bool: ...  # the search finds it
    def alias_targets(self) -> list[dict]: ...             # [{"name", "category", "query", "kind"}]
```

  - Append:

```python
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
```

- [ ] **Step 3:** `python -m unittest test_settings_view_models` → OK. Commit `feat(aliases): add the Aliases view-model - inline validation, saved as you go, target picker`.

### Task 5: The Aliases section in QML

**Files:** Create `companion/qml/Button.qml`, `AliasRow.qml`, `AliasTargetPanel.qml`, `AliasesSection.qml`; modify `AppWindow.qml`; test `test_app_window_qml.py`.

- [ ] **Step 1: Failing tests** — the shell context builds all four section view-models from one fake (`AliasesViewModel(self.services)` as `self.aliases`, returned under `"aliases"`; Task 7 adds `"diagnostics"`), and append:

```python
class AliasesSectionTests(AppWindowShellTests):
    def _open(self):
        self.window.showSection("aliases")
        self._settle(0.1)

    def _rows(self):
        found = []
        def walk(item):
            for child in item.childItems():
                if child.property("rowId") is not None and child.objectName() == "aliasRow":
                    found.append(child)
                walk(child)
        walk(self._find("aliasList"))
        return sorted(found, key=lambda row: row.property("rowId"))

    def _key(self, key):
        from PySide6 import QtTest
        QtTest.QTest.keyClick(self.window, key)
        self._settle(0.05)

    def test_lists_the_saved_aliases(self):
        self._open()
        self.assertEqual(self._find("aliasList").property("count"), 1)
        self.assertEqual(self._find("aliasSummary").property("text"), "aliases_summary|count=1")

    def test_add_appends_a_row_and_focuses_its_alias(self):
        self._open()
        self.window.requestActivate()
        self._click("addAliasButton")
        self._settle(0.1)
        self.assertEqual(self._find("aliasList").property("count"), 2)
        focused = self.window.activeFocusItem()
        self.assertEqual(focused.parentItem().objectName(), "aliasField")

    def test_typing_reaches_the_view_model(self):
        self._open()
        row = self._rows()[0]
        self._find_in(row, "aliasField").setProperty("text", "gauss")
        self._settle(0.05)
        self.assertEqual(self.aliases.model.rows()[0]["alias"], "gauss")

    def test_the_target_cell_opens_the_picker_and_a_double_click_picks(self):
        from PySide6 import QtTest
        self._open()
        row_id = self.aliases.add_alias()
        self.aliases.set_alias(row_id, "cd")
        self._settle(0.1)
        self._click_in_row(self._rows()[-1], "targetCell")
        self.assertTrue(self.aliases.pickerOpen)
        self.assertTrue(self._find("aliasTargetPanel").isVisible())
        self._find("targetSearch").setProperty("text", "dissolve")
        self._settle(0.05)
        first = self._find("targetList").property("currentItem")
        center = first.mapToScene(QtCore.QPointF(first.width() / 2, first.height() / 2)).toPoint()
        QtTest.QTest.mouseDClick(self.window, QtCore.Qt.MouseButton.LeftButton,
                                 QtCore.Qt.KeyboardModifier.NoModifier, center)
        self._settle(0.1)
        self.assertFalse(self.aliases.pickerOpen)
        self.assertEqual(self.aliases.model.rows()[-1]["target"], "Cross Dissolve")

    def test_escape_closes_the_picker(self):
        self._open()
        self.window.requestActivate()
        self.aliases.open_picker(self.aliases.model.rows()[0]["rowId"])
        self._settle(0.1)
        self._key(QtCore.Qt.Key.Key_Escape)
        self.assertFalse(self.aliases.pickerOpen)

    def test_a_problem_shows_under_the_row(self):
        self._open()
        row_id = self.aliases.add_alias()
        self.aliases.set_alias(row_id, "x")
        self.aliases.flush()
        self._settle(0.1)
        message = self._find_in(self._rows()[-1], "rowMessage")
        self.assertTrue(message.isVisible())
        self.assertEqual(message.property("text"), "aliases_required")

    def _click_in_row(self, row, name):
        from PySide6 import QtTest
        item = self._find_in(row, name)
        center = item.mapToScene(QtCore.QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QtTest.QTest.mouseClick(self.window, QtCore.Qt.MouseButton.LeftButton,
                                QtCore.Qt.KeyboardModifier.NoModifier, center)
        self._settle(0.1)
```

- [ ] **Step 2: QML** —

`companion/qml/Button.qml`:

```qml
import QtQuick
import "."

// A text button on the app window's surfaces; `primary` gets the accent.
Rectangle {
    id: button
    property string text
    property bool primary: false
    signal clicked()

    implicitWidth: label.implicitWidth + 2 * Theme.spaceLg
    implicitHeight: 30
    width: implicitWidth
    height: implicitHeight
    radius: Theme.radiusSm + 1
    color: primary ? (area.containsMouse ? Qt.lighter(Theme.accent, 1.1) : Theme.accent)
                   : (area.containsMouse ? Theme.surfaceOverlay : Theme.surfaceRaised)
    border.color: primary ? Theme.accent : (activeFocus ? Theme.accent : Theme.border)
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: text

    Text {
        id: label
        anchors.centerIn: parent
        text: button.text
        color: button.primary ? "white" : Theme.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody; font.weight: Font.Medium
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
    Keys.onReturnPressed: button.clicked()
    Keys.onSpacePressed: button.clicked()
}
```

`companion/qml/AliasRow.qml`:

```qml
import QtQuick
import "."

// One alias: the short name (edited in place), the query it stands for (picked from the
// catalog), a remove button, and a red note underneath when the row has a problem.
Item {
    id: row
    objectName: "aliasRow"
    required property int index
    required property int rowId
    required property string alias
    required property string target
    required property string rowState
    required property string message
    function focusAlias() { aliasField.takeFocus() }

    width: ListView.view ? ListView.view.width : 0
    height: message.length > 0 ? 64 : 46

    Row {
        id: fields
        x: Theme.spaceMd; y: 7
        width: parent.width - 2 * Theme.spaceMd
        spacing: Theme.spaceMd
        TextField {
            id: aliasField
            objectName: "aliasField"
            width: 170
            text: row.alias
            placeholder: i18n.t("aliases_alias_placeholder") + i18n.retranslate
            onTextChanged: aliases.set_alias(row.rowId, text)
        }
        Rectangle {
            objectName: "targetCell"
            width: parent.width - aliasField.width - removeButton.width - 2 * parent.spacing
            height: 32
            radius: Theme.radiusSm + 1
            color: targetArea.containsMouse ? Theme.surfaceOverlay : "transparent"
            border.color: row.rowState === "error" ? Theme.danger : Theme.border
            Text {
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceMd; anchors.rightMargin: Theme.spaceMd
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
                text: row.target.length > 0 ? row.target : (i18n.t("aliases_choose_target") + i18n.retranslate)
                color: row.target.length > 0 ? Theme.text : Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
            }
            MouseArea {
                id: targetArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: aliases.open_picker(row.rowId)
            }
        }
        IconButton {
            id: removeButton
            objectName: "removeButton"
            y: 4
            tip: i18n.t("aliases_remove") + i18n.retranslate
            onClicked: aliases.remove(row.rowId)
        }
    }
    Text {
        objectName: "rowMessage"
        visible: row.message.length > 0
        x: fields.x + 2; y: fields.y + 36
        width: fields.width
        text: row.message
        elide: Text.ElideRight
        color: row.rowState === "error" ? Theme.danger : Theme.warning
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }
}
```

`companion/qml/AliasTargetPanel.qml`:

```qml
import QtQuick
import "."

// The alias target picker. It slides over the section instead of opening another window;
// Enter or a double-click picks, Esc closes.
Rectangle {
    id: panel
    readonly property bool open: aliases.pickerOpen
    function pickCurrent() { if (list.currentItem) aliases.pick(list.currentItem.query) }

    color: Theme.surface
    border.color: Theme.border
    radius: Theme.radiusMd
    opacity: open ? 1 : 0
    visible: opacity > 0
    x: open ? 0 : Theme.slideDistance * 2
    Behavior on opacity { enabled: Theme.animationsEnabled; NumberAnimation { duration: Theme.durBase } }
    Behavior on x { enabled: Theme.animationsEnabled; NumberAnimation { duration: Theme.durBase; easing.type: Theme.easeDecel } }

    onOpenChanged: if (open) { search.text = ""; list.currentIndex = 0; search.takeFocus() }
    Keys.onEscapePressed: aliases.close_picker()

    MouseArea { anchors.fill: parent }  // nothing under the panel takes clicks while it is open

    Row {
        id: header
        x: Theme.spaceLg; y: Theme.spaceLg
        width: parent.width - 2 * Theme.spaceLg
        spacing: Theme.spaceMd
        TextField {
            id: search
            objectName: "targetSearch"
            width: parent.width - kindSelect.width - closeButton.width - 2 * parent.spacing
            placeholder: i18n.t("aliases_target_search") + i18n.retranslate
            onTextChanged: aliases.set_picker_query(text)
            onAccepted: panel.pickCurrent()
            onDownPressed: list.forceActiveFocus()
        }
        Select {
            id: kindSelect
            objectName: "targetKind"
            width: 190
            model: aliases.kinds
            textRole: "label"
            currentIndex: aliases.kindIndex
            onActivated: (index) => {
                aliases.set_picker_kind(aliases.kinds[index].code)
                kindSelect.currentIndex = Qt.binding(() => aliases.kindIndex)
            }
        }
        IconButton {
            id: closeButton
            objectName: "closePicker"
            y: 4
            tip: i18n.t("aliases_close_picker") + i18n.retranslate
            onClicked: aliases.close_picker()
        }
    }

    ListView {
        id: list
        objectName: "targetList"
        x: Theme.spaceLg
        y: header.y + header.height + Theme.spaceMd
        width: parent.width - 2 * Theme.spaceLg
        height: parent.height - y - Theme.spaceLg
        clip: true
        model: aliases.targets
        keyNavigationEnabled: true
        highlightMoveDuration: 0
        boundsBehavior: Flickable.StopAtBounds
        delegate: Rectangle {
            required property int index
            required property string name
            required property string category
            required property string query
            width: ListView.view.width
            height: 34
            radius: Theme.radiusSm
            color: ListView.isCurrentItem ? Theme.surfaceOverlay : "transparent"
            Text {
                anchors.left: parent.left; anchors.leftMargin: Theme.spaceMd
                anchors.right: categoryText.left; anchors.rightMargin: Theme.spaceMd
                anchors.verticalCenter: parent.verticalCenter
                text: parent.name; color: Theme.text; elide: Text.ElideRight
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
            }
            Text {
                id: categoryText
                anchors.right: parent.right; anchors.rightMargin: Theme.spaceMd
                anchors.verticalCenter: parent.verticalCenter
                text: parent.category; color: Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
            }
            MouseArea {
                anchors.fill: parent
                onClicked: list.currentIndex = parent.index
                onDoubleClicked: aliases.pick(parent.query)
            }
        }
        Keys.onReturnPressed: panel.pickCurrent()
        Keys.onEnterPressed: panel.pickCurrent()
    }
}
```

`companion/qml/AliasesSection.qml`:

```qml
import QtQuick
import "."

Item {
    objectName: "aliasesSection"
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0

    Row {
        id: toolbar
        width: parent.width
        spacing: Theme.spaceMd
        Button {
            id: addButton
            objectName: "addAliasButton"
            primary: true
            text: i18n.t("aliases_add") + i18n.retranslate
            onClicked: aliases.add_alias()
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - addButton.width - parent.spacing
            wrapMode: Text.WordWrap
            text: i18n.t("aliases_hint") + i18n.retranslate
            color: Theme.textFaint
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
    }

    Rectangle {
        y: toolbar.height + Theme.spaceMd
        width: parent.width
        height: parent.height - y - summary.height - Theme.spaceMd
        radius: Theme.radiusMd
        color: Theme.surfaceRaised
        border.color: Theme.border

        ListView {
            id: list
            objectName: "aliasList"
            anchors.fill: parent
            anchors.margins: Theme.spaceXs
            clip: true
            model: aliases.model
            boundsBehavior: Flickable.StopAtBounds
            delegate: AliasRow {}
        }
        Text {
            anchors.centerIn: parent
            visible: list.count === 0
            text: i18n.t("aliases_empty") + i18n.retranslate
            color: Theme.textFaint
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
        }
    }

    Text {
        id: summary
        objectName: "aliasSummary"
        anchors.bottom: parent.bottom
        text: aliases.summary
        color: Theme.textFaint
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }

    Connections {
        target: aliases
        function onRowAdded(rowId) {
            list.positionViewAtEnd()
            Qt.callLater(() => { const item = list.itemAtIndex(list.count - 1); if (item) item.focusAlias() })
        }
    }

    AliasTargetPanel {
        objectName: "aliasTargetPanel"
        width: parent.width
        height: parent.height
    }
}
```

In `AppWindow.qml`, `page_aliases` gets `fillsHeight: true` and `AliasesSection {}` in place of its placeholder.

- [ ] **Step 3:** `python -m unittest test_app_window_qml` → OK (zero QML warnings). Commit `feat(app-window): add the Aliases section with the sliding target picker`.

### Task 6: Wire Aliases into the app

**Files:** Modify `companion/app.py`; test `companion/tests/test_palette_boot.py`.

- [ ] **Step 1: Failing boot test** (before `test_selection_moves`):

```python
    def test_aliases_section_saves_valid_rows_only(self):
        from unittest import mock
        self.palette.show_app_window("aliases")
        self._settle(0.1)
        aliases = self.palette.aliases_settings
        before = len(aliases.model.rows())
        try:
            with mock.patch.object(app, "save_alias_entries") as save:   # never the real settings file
                row_id = aliases.add_alias()
                aliases.set_alias(row_id, "zz-boot-test")   # no target: an error, so not saved
                aliases.flush()
                save.assert_not_called()
                self.assertEqual(aliases.model.rows()[-1]["rowState"], "error")
        finally:
            aliases.remove(row_id)
            with mock.patch.object(app, "save_alias_entries"):
                aliases.flush()
            self.assertEqual(len(aliases.model.rows()), before)
            self.palette.app_window.hide()
```

- [ ] **Step 2: Wire** — strings after `"shortcuts_register_failed"`:

```python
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
```

  `AppSettingsServices` gains:

```python
    def save_alias_entries(self, entries: list[dict]) -> None:
        save_alias_entries(entries)

    def alias_target_exists(self, target: str, entries: list[dict]) -> bool:
        return bool(resolve_action_query_items(self.palette.loader, target, limit=1, alias_entries=entries))

    def alias_targets(self) -> list[dict]:
        return build_alias_target_catalog(self.palette.loader)
```

  imports `AliasesViewModel`; `__init__` adds `self.aliases_settings = None`; `_app_window_context` builds it and connects `self.aliases_settings.saved.connect(self.shortcuts_settings.refresh)` (aliases are commands in the shortcut catalog) and returns it under `"aliases"`; `show_app_window`'s reopen branch adds `self.aliases_settings.refresh_targets()`; `on_language_changed` adds the same when it exists; `shutdown` adds `self.aliases_settings.flush()` when it exists.

- [ ] **Step 3:** boot tests, pyflakes, `npm run validate`, render en/pt (a row with a red note, the picker open). Commit `feat(app-window): wire the Aliases section into the app`.

---

## Part 3 — Plan D: Diagnostics, and the switch-over

### Task 7: Translatable diagnostics and the Diagnostics view-model

**Files:** Modify `companion/app.py` (`APP_VERSION`, `collect_diagnostics`, strings); `companion/settings_view_models.py`; tests `test_app.py`, `test_settings_view_models.py`.

**Interfaces:** `collect_diagnostics(palette)` rows: `key, name, healthy, details, recommendation, action` — all text through `tr`; the Premiere row has no action (a hint only). `SettingsServices` gains `diagnostics()`, `run_diagnostic_action(action) -> str`, `reload_catalogs() -> bool`, `app_version() -> str`, `log_path() -> str`, `open_log()`. `DiagnosticsViewModel(services)`: properties `model` (roles `key, name, healthy, details, recommendation, action, actionLabel, note`), `summary`, `status`, `version`, `logPath`, `devBuild`; signal `sectionRequested(str)`; slots `refresh()`, `run_action(str key)`, `reload_catalogs()`, `open_log()`.

- [ ] **Step 1: Failing tests** — `test_app.py`:

```python
class AppVersionTests(unittest.TestCase):
    def test_matches_the_plugin_manifest(self):
        manifest = json.loads((Path(app.__file__).resolve().parent.parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(app.APP_VERSION, manifest["version"])


class DiagnosticsTests(unittest.TestCase):
    def palette(self, failed=()):
        from types import SimpleNamespace
        listener = SimpleNamespace(
            _specs=[app.HotkeySpec(1, "toggle_palette", 0, 0x20, True, "toggle_palette"),
                    app.HotkeySpec(100, "x", 0, 0x7C, True, "custom_action")],
            _registered_hotkey_ids={1}, _failed_spec_ids=set(failed))
        adapter = SimpleNamespace(diagnostics=lambda: {"backend": "uxp", "authenticated": True, "port": 58756,
                                                       "listening": True, "preset_catalog_available": False})
        snapshot = SimpleNamespace(source="uxp", count=930, load_issues=())
        return SimpleNamespace(loader=SimpleNamespace(snapshot=snapshot), hotkey_listener=listener,
                               execution_adapter=adapter)

    def run_checks(self, palette):
        from unittest import mock
        with mock.patch.object(app, "premiere_is_running", return_value=False), \
             mock.patch.object(app, "find_premiere_command_shortcut", return_value=(None, None)):
            return {row["key"]: row for row in app.collect_diagnostics(palette)}

    def test_rows_are_translated_and_the_premiere_row_is_only_a_hint(self):
        rows = self.run_checks(self.palette())
        self.assertEqual(rows["premiere"]["name"], app.tr("diag_premiere"))
        self.assertFalse(rows["premiere"]["healthy"])
        self.assertEqual(rows["premiere"]["recommendation"], app.tr("diag_premiere_fix"))
        self.assertEqual(rows["premiere"]["action"], "")
        self.assertEqual(rows["preset_catalog"]["action"], "import_preset_catalog")

    def test_shortcuts_are_healthy_unless_windows_refused_one(self):
        self.assertTrue(self.run_checks(self.palette())["global_shortcuts"]["healthy"])
        self.assertFalse(self.run_checks(self.palette(failed={100}))["global_shortcuts"]["healthy"])
```

(`test_app.py` already imports `json` and `Path`.) `test_settings_view_models.py`: `FakeSettingsServices.__init__` gains

```python
        self.checks = [
            {"key": "premiere", "name": "diag_premiere", "healthy": True, "details": "", "recommendation": "diag_ready", "action": ""},
            {"key": "catalog", "name": "diag_catalog", "healthy": False, "details": "", "recommendation": "diag_catalog_fix", "action": "refresh_catalog"},
            {"key": "global_shortcuts", "name": "diag_global_shortcuts", "healthy": True, "details": "", "recommendation": "diag_ready", "action": "edit_shortcuts"},
            {"key": "preset_catalog", "name": "diag_preset_catalog", "healthy": False, "details": "", "recommendation": "diag_preset_catalog_fix", "action": "import_preset_catalog"},
        ]
        self.plugin_connected = True
        self.log = ""
```

and methods

```python
    def diagnostics(self):
        return [dict(check) for check in self.checks]

    def run_diagnostic_action(self, action):
        self.calls.append(("run_diagnostic_action", action))
        return "diag_import_done" if action == "import_preset_catalog" else ""

    def reload_catalogs(self):
        self.calls.append(("reload_catalogs",))
        return self.plugin_connected

    def app_version(self):
        return "0.54.0"

    def log_path(self):
        return self.log

    def open_log(self):
        self.calls.append(("open_log",))
```

append:

```python
class DiagnosticsViewModelTests(unittest.TestCase):
    def setUp(self):
        self.services = FakeSettingsServices()
        self.vm = DiagnosticsViewModel(self.services)

    def row(self, key):
        return next(row for row in self.vm.model.rows() if row["key"] == key)

    def test_rows_summary_and_action_labels(self):
        self.assertEqual(self.vm.summary, "diag_summary_attention|count=2")
        self.assertEqual(self.row("catalog")["actionLabel"], "diag_action_refresh_catalog")
        self.assertEqual(self.row("premiere")["actionLabel"], "")
        self.assertEqual(self.vm.version, "diag_version|version=0.54.0")

    def test_all_healthy_says_so(self):
        for check in self.services.checks:
            check["healthy"] = True
        self.vm.refresh()
        self.assertEqual(self.vm.summary, "diag_summary_ok")

    def test_an_action_runs_through_the_services(self):
        self.vm.run_action("catalog")
        self.assertEqual(self.services.calls, [("run_diagnostic_action", "refresh_catalog")])

    def test_edit_shortcuts_asks_for_the_shortcuts_section(self):
        asked = []
        self.vm.sectionRequested.connect(asked.append)
        self.vm.run_action("global_shortcuts")
        self.assertEqual(asked, ["shortcuts"])
        self.assertEqual(self.services.calls, [])

    def test_an_actions_result_shows_on_its_row(self):
        self.vm.run_action("preset_catalog")
        self.assertEqual(self.row("preset_catalog")["note"], "diag_import_done")

    def test_reload_catalogs_says_what_happened(self):
        self.vm.reload_catalogs()
        self.assertEqual(self.vm.status, "diag_reload_requested")
        self.services.plugin_connected = False
        self.vm.reload_catalogs()
        self.assertEqual(self.vm.status, "diag_reload_offline")

    def test_the_log_is_offered_only_in_the_dev_build(self):
        self.assertFalse(self.vm.devBuild)
        self.services.log = r"C:\x\fxpalette.log"
        self.vm.refresh()
        self.assertTrue(self.vm.devBuild)
        self.assertEqual(self.vm.logPath, r"C:\x\fxpalette.log")
        self.vm.open_log()
        self.assertEqual(self.services.calls[-1], ("open_log",))
```

(the import line adds `DiagnosticsViewModel`). Run → failures.

- [ ] **Step 2: Implement** —
  - `app.py`: `APP_VERSION = "0.54.0"  # kept equal to manifest.json by test_app.AppVersionTests` near the top constants. `collect_diagnostics` becomes:

```python
def collect_diagnostics(palette) -> list[dict]:
    """The Diagnostics section's health checks: translated rows, each with its recommended action."""
    snapshot = palette.loader.snapshot
    premiere_running = premiere_is_running()
    catalog_healthy = snapshot.source != "fallback" and snapshot.count > 0 and not snapshot.load_issues
    _nest_shortcut, kys_file = find_premiere_command_shortcut("cmd.clip.nestify")
    listener = getattr(palette, "hotkey_listener", None)
    specs = getattr(listener, "_specs", ())
    refused = len(getattr(listener, "_failed_spec_ids", ()))
    custom = sum(1 for spec in specs if spec.callback_name == "custom_action")
    shortcuts_healthy = listener is not None and 1 in getattr(listener, "_registered_hotkey_ids", ()) and not refused
    adapter = palette.execution_adapter.diagnostics()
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
        row("global_shortcuts", shortcuts_healthy, tr("diag_shortcuts_details", count=custom, refused=refused),
            "edit_shortcuts"),
        row("executor", executor_healthy, str(adapter.get("backend", "unknown")).upper(), "open_data_folder"),
        # None means "not yet known" (the plugin's restore-from-token round trip is still
        # pending): healthy, rather than a false alarm on every start-up.
        row("preset_catalog", not presets_known_missing,
            tr("diag_preset_imported" if adapter.get("preset_catalog_available") else "diag_preset_not_imported"),
            "import_preset_catalog" if presets_known_missing else ""),
    ]
```

  Strings after the aliases block:

```python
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
    "diag_uxp_transport_fix": {"en": "Load the FX.palette plugin in Premiere (UDT: Load & Watch).", "pt": "Carregue o plugin FX.palette no Premiere (UDT: Load & Watch)."},
    "diag_shortcut_profile": {"en": "Premiere shortcut profile", "pt": "Perfil de atalhos do Premiere"},
    "diag_shortcut_profile_fix": {"en": "Open Premiere and save a keyboard shortcut profile.", "pt": "Abra o Premiere e salve um perfil de atalhos."},
    "diag_global_shortcuts": {"en": "Shortcuts", "pt": "Atalhos"},
    "diag_shortcuts_details": {"en": "{count} custom · {refused} refused by Windows", "pt": "{count} personalizados · {refused} recusados pelo Windows"},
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
```

  - `settings_view_models.py`: protocol additions

```python
    # Diagnostics
    def diagnostics(self) -> list[dict]: ...     # rows: key, name, healthy, details, recommendation, action
    def run_diagnostic_action(self, action: str) -> str: ...  # a note for the row, or ""
    def reload_catalogs(self) -> bool: ...       # False when the plugin isn't connected
    def app_version(self) -> str: ...
    def log_path(self) -> str: ...               # "" in the release build (no log)
    def open_log(self) -> None: ...
```

  and append:

```python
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
    def reload_catalogs(self) -> None:
        connected = self._services.reload_catalogs()
        self._status = self._services.translate("diag_reload_requested" if connected else "diag_reload_offline")
        self.statusChanged.emit()
        self.refresh()

    @QtCore.Slot()
    def open_log(self) -> None:
        self._services.open_log()
```

- [ ] **Step 3:** `python -m unittest test_app test_settings_view_models` → OK. Commit `feat(diagnostics): translatable health checks and the Diagnostics view-model`.

### Task 8: The Diagnostics section in QML, and its wiring

**Files:** Create `companion/qml/DiagnosticRow.qml`, `DiagnosticsSection.qml`; modify `AppWindow.qml`, `app.py`; tests `test_app_window_qml.py`, `test_palette_boot.py`.

- [ ] **Step 1: Failing tests** — the shell context adds `self.diagnostics = DiagnosticsViewModel(self.services)` under `"diagnostics"`; append:

```python
class DiagnosticsSectionTests(AppWindowShellTests):
    def _open(self):
        self.window.showSection("diagnostics")
        self._settle(0.1)

    def _row(self, key):
        def walk(item):
            for child in item.childItems():
                if child.objectName() == "diagnosticRow" and child.property("key") == key:
                    return child
                found = walk(child)
                if found is not None:
                    return found
            return None
        return walk(self._find("diagnosticsSection"))

    def test_every_check_is_a_row_with_its_action(self):
        self._open()
        self.assertEqual(self._find("diagSummary").property("text"), "diag_summary_attention|count=2")
        self.assertTrue(self._find_in(self._row("catalog"), "actionButton").isVisible())
        self.assertFalse(self._find_in(self._row("premiere"), "actionButton").isVisible())

    def test_edit_shortcuts_switches_to_the_shortcuts_section(self):
        self._open()
        button = self._find_in(self._row("global_shortcuts"), "actionButton")
        from PySide6 import QtTest
        center = button.mapToScene(QtCore.QPointF(button.width() / 2, button.height() / 2)).toPoint()
        QtTest.QTest.mouseClick(self.window, QtCore.Qt.MouseButton.LeftButton,
                                QtCore.Qt.KeyboardModifier.NoModifier, center)
        self._settle(0.1)
        self.assertEqual(self.window.property("section"), "shortcuts")

    def test_the_log_row_only_in_the_dev_build(self):
        self._open()
        self.assertFalse(self._find("logCard").isVisible())
        self.services.log = r"C:\x\fxpalette.log"
        self.diagnostics.refresh()
        self._settle(0.05)
        self.assertTrue(self._find("logCard").isVisible())
```

  and the boot test (before `test_selection_moves`):

```python
    def test_diagnostics_section_lists_the_checks(self):
        self.palette.show_app_window("diagnostics")
        self._settle(0.1)
        keys = [row["key"] for row in self.palette.diagnostics_settings.model.rows()]
        self.assertEqual(keys, ["premiere", "catalog", "uxp_transport", "shortcut_profile", "global_shortcuts",
                                "executor", "preset_catalog"])
        self.palette.app_window.hide()
```

- [ ] **Step 2: QML** —

`companion/qml/DiagnosticRow.qml`:

```qml
import QtQuick
import "."

// One health check: a status dot, its name and details, the recommendation, the recommended
// action as a button, and what that action last reported.
Item {
    id: row
    objectName: "diagnosticRow"
    required property int index
    required property string key
    required property string name
    required property bool healthy
    required property string details
    required property string recommendation
    required property string action
    required property string actionLabel
    required property string note

    width: parent ? parent.width : 0
    height: Math.max(58, texts.implicitHeight + 2 * Theme.spaceMd)

    Rectangle {
        visible: row.index > 0
        x: Theme.spaceLg; width: parent.width - 2 * Theme.spaceLg; height: 1
        color: Theme.border
    }
    Rectangle {
        objectName: "statusDot"
        x: Theme.spaceLg
        anchors.top: texts.top; anchors.topMargin: 5
        width: 8; height: 8; radius: 4
        color: row.healthy ? Theme.success : Theme.warning
    }
    Column {
        id: texts
        anchors.left: parent.left; anchors.leftMargin: Theme.spaceLg + 8 + Theme.spaceMd
        anchors.right: actionButton.left; anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        Row {
            width: parent.width
            spacing: Theme.spaceSm
            Text {
                id: nameText
                text: row.name; color: Theme.text
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody; font.weight: Font.Medium
            }
            Text {
                anchors.baseline: nameText.baseline
                width: Math.min(implicitWidth, parent.width - nameText.width - parent.spacing)
                text: row.details; color: Theme.textFaint; elide: Text.ElideMiddle
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
            }
        }
        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            text: row.recommendation
            color: row.healthy ? Theme.textMuted : Theme.warning
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
        Text {
            objectName: "rowNote"
            visible: row.note.length > 0
            width: parent.width
            wrapMode: Text.WordWrap
            text: row.note; color: Theme.accent
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
    }
    Button {
        id: actionButton
        objectName: "actionButton"
        visible: row.action.length > 0
        anchors.right: parent.right; anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        text: row.actionLabel
        onClicked: diagnostics.run_action(row.key)
    }
}
```

`companion/qml/DiagnosticsSection.qml`:

```qml
import QtQuick
import "."

Column {
    objectName: "diagnosticsSection"
    width: parent ? parent.width : 0
    spacing: Theme.spaceLg

    Item {
        width: parent.width
        height: Math.max(refreshButton.height, summaryText.implicitHeight)
        Text {
            id: summaryText
            objectName: "diagSummary"
            anchors.left: parent.left
            anchors.right: reloadButton.left; anchors.rightMargin: Theme.spaceMd
            anchors.verticalCenter: parent.verticalCenter
            text: diagnostics.summary; color: Theme.text; elide: Text.ElideRight
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody; font.weight: Font.Medium
        }
        Button {
            id: reloadButton
            objectName: "reloadCatalogsButton"
            anchors.right: refreshButton.left; anchors.rightMargin: Theme.spaceSm
            anchors.verticalCenter: parent.verticalCenter
            text: i18n.t("diag_reload_catalogs") + i18n.retranslate
            onClicked: diagnostics.reload_catalogs()
        }
        Button {
            id: refreshButton
            objectName: "refreshDiagnosticsButton"
            primary: true
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            text: i18n.t("diag_refresh") + i18n.retranslate
            onClicked: diagnostics.refresh()
        }
    }

    Text {
        objectName: "diagStatus"
        visible: diagnostics.status.length > 0
        width: parent.width
        wrapMode: Text.WordWrap
        text: diagnostics.status; color: Theme.textMuted
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }

    Card {
        Repeater {
            model: diagnostics.model
            delegate: DiagnosticRow {}
        }
    }

    Card {
        objectName: "logCard"
        visible: diagnostics.devBuild
        SettingRow {
            label: i18n.t("diag_log") + i18n.retranslate
            hint: diagnostics.logPath
            Button {
                objectName: "openLogButton"
                text: i18n.t("diag_open_log") + i18n.retranslate
                onClicked: diagnostics.open_log()
            }
        }
    }

    Text {
        objectName: "diagVersion"
        text: diagnostics.version; color: Theme.textFaint
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }
}
```

In `AppWindow.qml`, `page_diagnostics` holds `DiagnosticsSection {}` in place of its placeholder, and the window gets

```qml
    Connections {
        target: diagnostics
        function onSectionRequested(name) { win.showSection(name) }
    }
```

- [ ] **Step 3: Wire** — `app.py`: `_open_folder(path)` helper beside `premiere_is_running`:

```python
def _open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))
```

  `AppSettingsServices` gains:

```python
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
        if app_log.LOG_FILE is None:
            return
        target = app_log.LOG_FILE if app_log.LOG_FILE.exists() else app_log.LOG_FILE.parent
        target.parent.mkdir(parents=True, exist_ok=True) if target is app_log.LOG_FILE else target.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(target)))
```

  imports `DiagnosticsViewModel`; `__init__` `self.diagnostics_settings = None`; `_app_window_context` builds it and returns it under `"diagnostics"`; reopen branch and `on_language_changed` call `self.diagnostics_settings.refresh()`; `_on_loader_snapshot_ready` refreshes it when the app window is visible.

- [ ] **Step 4:** QML + boot tests, pyflakes, `npm run validate`, render en/pt. Commit `feat(app-window): add the Diagnostics section`.

### Task 9: Switch the tray over and delete the old dialogs

**Files:** Modify `companion/app.py`, `CLAUDE.md`; test `test_app.py`.

- [ ] **Step 1: Failing test** — append to `test_app.py`:

```python
class OldDialogsRemovedTests(unittest.TestCase):
    """Settings, shortcuts, aliases and diagnostics live in the app window now."""

    def test_the_widget_dialogs_are_gone(self):
        for name in ("QtSettingsCenter", "QtHotkeyCatalogEditor", "QtAliasTargetPicker"):
            self.assertFalse(hasattr(app, name), name)
        for name in ("show_settings_center", "show_hotkey_editor"):
            self.assertFalse(hasattr(app.QtEffectPalette, name), name)
        for key in ("tray_app_window_preview", "tray_hotkeys_restart"):
            self.assertNotIn(key, app.STRINGS)

    def test_the_tray_opens_the_app_window(self):
        opened = []

        class FakeRoot:
            def winfo_exists(self):
                return True

            def after(self, _delay, callback):
                callback()

        class FakePalette:
            root = FakeRoot()

            def show_app_window(self, section="general"):
                opened.append(section)

        tray = app.SystemTrayController(FakePalette())
        tray._show_settings()
        tray._edit_hotkeys()
        self.assertEqual(opened, ["general", "shortcuts"])
```

- [ ] **Step 2: Implement** —
  - `SystemTrayController._show_settings` → `self._run_on_ui(lambda: self.palette.show_app_window("general"))`; `_edit_hotkeys` → `self._run_on_ui(lambda: self.palette.show_app_window("shortcuts"))`; delete `_show_app_window` and the DEV preview menu item.
  - Delete `QtHotkeyCatalogEditor`, `QtAliasTargetPicker`, `QtSettingsCenter` (the block between `class QtHotkeyCatalogEditor` and `class AppQueryServices`), `QtEffectPalette.show_hotkey_editor` / `show_settings_center`, and the strings `tray_app_window_preview`, `tray_hotkeys_restart`. Fix whatever pyflakes then reports unused.
  - `CLAUDE.md`: the companion paragraph lists `QtEffectPalette`, the QML app window (`settings_view_models.py`, `window_chrome.py`, `shortcut_keys.py`, `premiere_names.py`) instead of the deleted dialogs.

- [ ] **Step 3:** `npm run validate`, pyflakes. Commit `refactor(app-window): the tray opens the app window; delete the old settings, shortcut and alias dialogs`.

---

## After this plan

Host test with the user, Premiere open: Shortcuts (remove button; a bare "S" shortcut works in Premiere and the S key works everywhere else; the Premiere-collision note names the command), Aliases (add, type, pick a target, remove, a red row), Diagnostics (every action; reload catalogs; the DEV log row), the tray's Settings and Edit custom shortcuts opening the window, language switched live. Record the result in `TECHNICAL_PLAN.md` and `STATUS.md`.
