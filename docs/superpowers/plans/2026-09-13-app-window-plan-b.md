# App window, Plan B: the Shortcuts section — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The app window's Shortcuts section replaces today's shortcut editor: the same catalog, searchable and filterable, with keyboard capture, inline validation and changes saved and re-registered live.

**Architecture:** A pure-Python `ShortcutsViewModel` (catalog, filter, validation, debounced save) over the existing `SettingsServices` object, a `ShortcutCatalogModel` for the QML list, and a small `shortcut_keys` module that turns a key press into a shortcut string. Capture goes through a Python event filter on the window that reads the Windows virtual-key code Qt reports with each key press — the same code `RegisterHotKey` takes, so it is right on any layout (pt-BR AltGr included); offscreen, where that code is 0, the Qt key is mapped instead. The old `QtHotkeyCatalogEditor` stays in use from the tray until Plan D.

**Tech Stack:** PySide6 6.11.1 (QtCore, QtGui, Qt Quick), Python 3.14, `unittest` with offscreen Qt.

**Spec:** `docs/superpowers/specs/2026-09-12-app-window-design.md` (section "Shortcuts", risks 1 and 3). One refinement: the spec says the combination is "built in QML from the key event"; QML's `KeyEvent` has no virtual-key code, so the event filter builds it in Python instead — same behaviour, and it is what makes AltGr and ABNT2 keys right.

## Global Constraints

- Apply immediately: no Save/Cancel, no blocking pop-ups; problems shown inline on the row.
- Reserved: **Ctrl+Space** (palette) and **Ctrl+Q** (quit).
- A Premiere keyboard-profile collision is **saved**, with an amber note naming the Premiere command.
- Saves are debounced ~300 ms; `HotkeyListener.reload()` runs after each save.
- Catalog exactly as today's editor builds it; project items excluded; orphaned saved entries kept under "Custom".
- Every string through `tr` / `i18n.t` + `i18n.retranslate` (en and pt).
- Tests never write the user's real settings or log (mock `save_custom_hotkey_entries`).
- Settings path unchanged; the plugin side untouched.
- Never commit `.gitattributes`, `companion/data/uxp_*.json`, `premiere_shortcut_configuration.log` or `fxpalette.log`.
- Commit messages end with `Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>`.
- `app.py` has CRLF line endings: edit it with exact-match replacements that keep them.

## File Structure

- Create `companion/shortcut_keys.py` — key names, `shortcut_text`, `vk_from_qt_key`, `ShortcutKeyFilter`, `install_shortcut_capture`.
- Modify `companion/app.py` — `parse_hotkey_shortcut` learns Win, the numpad and two ABNT2/ISO keys; `HotkeyListener.failed_custom_entry_indexes()`; `AppSettingsServices` shortcut methods; wiring; strings.
- Modify `companion/settings_view_models.py` — `build_shortcut_catalog`, `ShortcutCatalogModel`, `ShortcutsViewModel`.
- Create `companion/qml/TextField.qml`, `companion/qml/ShortcutRow.qml`, `companion/qml/ShortcutsSection.qml`; modify `SectionPage.qml` (`fillsHeight`) and `AppWindow.qml`.
- Tests: create `companion/tests/test_shortcut_keys.py`; modify `test_app.py`, `test_settings_view_models.py`, `test_app_window_qml.py`, `test_palette_boot.py`.

---

### Task 1: Key names, capture filter, and what Windows refused

**Files:**
- Create: `companion/shortcut_keys.py`, `companion/tests/test_shortcut_keys.py`
- Modify: `companion/app.py` (constants near `MOD_NOREPEAT`, `HOTKEY_MODIFIER_NAMES`, `parse_hotkey_shortcut`, `hotkey_spec_to_pynput`, `load_custom_hotkey_specs`, `HotkeyListener`)
- Test: `companion/tests/test_app.py`

**Interfaces:**
- Produces: `shortcut_keys.shortcut_text(vk, *, ctrl=False, alt=False, shift=False, win=False) -> str | None`; `shortcut_keys.key_name(vk) -> str | None`; `shortcut_keys.vk_from_qt_key(key: int, *, keypad=False) -> int | None`; `shortcut_keys.MODIFIER_VKS`, `VK_BACK`, `VK_TAB`, `VK_ESCAPE`, `VK_SPACE`, `VK_DELETE`, `EXTRA_KEY_VKS`; `shortcut_keys.ShortcutKeyFilter(view_model, parent)` (calls `view_model.handle_key(vk, ctrl=, alt=, shift=, win=)` while `view_model.capturing`); `shortcut_keys.install_shortcut_capture(window, view_model) -> ShortcutKeyFilter`. `app.MOD_WIN`, `app.CUSTOM_HOTKEY_START_ID = 100`, `HotkeyListener.failed_custom_entry_indexes() -> tuple[int, ...]`; `hotkey_spec_to_pynput` may now return `None`.

- [ ] **Step 1: Write the failing tests** — `companion/tests/test_shortcut_keys.py`:

```python
"""Key press -> shortcut text, off-host. The Windows virtual-key path is host-tested."""

from __future__ import annotations

import unittest

from PySide6 import QtCore

import shortcut_keys
from shortcut_keys import shortcut_text, vk_from_qt_key


def qt_key(name: str) -> int:
    return int(getattr(QtCore.Qt.Key, name).value)


class ShortcutTextTests(unittest.TestCase):
    def test_modifiers_are_written_ctrl_alt_shift_win(self):
        self.assertEqual(shortcut_text(0x7C, ctrl=True, alt=True, shift=True, win=True), "Ctrl+Alt+Shift+Win+F13")
        self.assertEqual(shortcut_text(0x51, ctrl=True), "Ctrl+Q")

    def test_key_names(self):
        cases = {0x41: "A", 0x35: "5", 0x87: "F24", 0x20: "Space", 0xBD: "-", 0xDE: "'",
                 0x60: "Num0", 0x6B: "NumAdd", 0x6F: "NumDivide", 0xC1: "AbntC1", 0xE2: "Oem102"}
        for vk, name in cases.items():
            self.assertEqual(shortcut_text(vk), name, hex(vk))

    def test_keys_that_cannot_be_a_hotkey(self):
        for vk in (0x08, 0x09, 0x0D, 0x1B, 0x2E, 0x11, 0x5B, 0xA4):
            self.assertIsNone(shortcut_text(vk, ctrl=True), hex(vk))

    def test_modifier_keys_alone_only_build_a_combination(self):
        for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA5):
            self.assertIn(vk, shortcut_keys.MODIFIER_VKS)
        self.assertNotIn(0x7C, shortcut_keys.MODIFIER_VKS)


class QtKeyMappingTests(unittest.TestCase):
    def test_letters_digits_and_function_keys(self):
        self.assertEqual(vk_from_qt_key(qt_key("Key_Q")), 0x51)
        self.assertEqual(vk_from_qt_key(qt_key("Key_5")), 0x35)
        self.assertEqual(vk_from_qt_key(qt_key("Key_F13")), 0x7C)
        self.assertEqual(vk_from_qt_key(qt_key("Key_F24")), 0x87)

    def test_the_numpad_is_its_own_keys(self):
        self.assertEqual(vk_from_qt_key(qt_key("Key_5"), keypad=True), 0x65)
        self.assertEqual(vk_from_qt_key(qt_key("Key_Minus"), keypad=True), 0x6D)
        self.assertEqual(vk_from_qt_key(qt_key("Key_Minus")), 0xBD)

    def test_editing_and_modifier_keys(self):
        self.assertEqual(vk_from_qt_key(qt_key("Key_Escape")), 0x1B)
        self.assertEqual(vk_from_qt_key(qt_key("Key_Backspace")), 0x08)
        self.assertEqual(vk_from_qt_key(qt_key("Key_Delete")), 0x2E)
        self.assertEqual(vk_from_qt_key(qt_key("Key_Backtab")), 0x09)
        self.assertEqual(vk_from_qt_key(qt_key("Key_Control")), 0x11)

    def test_unknown_keys_map_to_nothing(self):
        self.assertIsNone(vk_from_qt_key(qt_key("Key_Ccedilla")))


class FakeCapturingViewModel:
    def __init__(self):
        self.capturing = True
        self.keys = []

    def handle_key(self, vk, *, ctrl, alt, shift, win):
        self.keys.append((vk, ctrl, alt, shift, win))


class ShortcutKeyFilterTests(unittest.TestCase):
    def setUp(self):
        from PySide6 import QtGui
        self.QtGui = QtGui
        self.vm = FakeCapturingViewModel()
        self.filter = shortcut_keys.ShortcutKeyFilter(self.vm)

    def _press(self, key, modifiers=QtCore.Qt.KeyboardModifier.NoModifier):
        event = self.QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key, modifiers)
        return self.filter.eventFilter(None, event)

    def test_while_capturing_every_press_is_taken_tab_included(self):
        ctrl = QtCore.Qt.KeyboardModifier.ControlModifier
        self.assertTrue(self._press(QtCore.Qt.Key.Key_F13, ctrl))
        self.assertTrue(self._press(QtCore.Qt.Key.Key_Backtab, QtCore.Qt.KeyboardModifier.ShiftModifier))
        self.assertEqual(self.vm.keys, [(0x7C, True, False, False, False), (0x09, False, False, True, False)])

    def test_not_capturing_lets_keys_through(self):
        self.vm.capturing = False
        self.assertFalse(self._press(QtCore.Qt.Key.Key_A))
        self.assertEqual(self.vm.keys, [])


if __name__ == "__main__":
    unittest.main()
```

Append to `companion/tests/test_app.py`:

```python
class HotkeyParsingTests(unittest.TestCase):
    def test_win_modifier_and_numpad_keys(self):
        self.assertEqual(app.parse_hotkey_shortcut("Win+Num5"), (app.MOD_NOREPEAT | app.MOD_WIN, 0x65))
        self.assertEqual(app.parse_hotkey_shortcut("Ctrl+NumAdd"), (app.MOD_NOREPEAT | app.MOD_CONTROL, 0x6B))
        self.assertEqual(app.parse_hotkey_shortcut("Alt+AbntC1"), (app.MOD_NOREPEAT | app.MOD_ALT, 0xC1))

    def test_every_captured_combination_parses_back_to_its_key(self):
        import shortcut_keys
        for vk in range(0x100):
            text = shortcut_keys.shortcut_text(vk, ctrl=True, shift=True)
            if text is None:
                continue
            self.assertEqual(app.parse_hotkey_shortcut(text),
                             (app.MOD_NOREPEAT | app.MOD_CONTROL | app.MOD_SHIFT, vk), text)

    def test_keys_pynput_cannot_name_are_left_out_of_its_fallback(self):
        numpad = app.HotkeySpec(100, "n", app.MOD_NOREPEAT, 0x65, True, "custom_action")
        self.assertIsNone(app.hotkey_spec_to_pynput(numpad))
        win = app.HotkeySpec(101, "w", app.MOD_NOREPEAT | app.MOD_WIN, 0x41, True, "custom_action")
        self.assertEqual(app.hotkey_spec_to_pynput(win), "<cmd>+a")


class HotkeyRegistrationFailureTests(unittest.TestCase):
    def test_refused_custom_entries_are_reported_by_their_position(self):
        from unittest import mock
        with mock.patch.object(app, "load_custom_hotkey_specs", return_value=[]):
            listener = app.HotkeyListener(palette=None)

        class FakeUser32:
            def RegisterHotKey(self, hwnd, hotkey_id, modifiers, vk):
                return 0 if hotkey_id in (3, 102) else 1

        for spec_id in (1, 3, 100, 102):
            spec = app.HotkeySpec(spec_id, f"s{spec_id}", app.MOD_NOREPEAT, 0x41, True, "custom_action")
            listener._register_native_hotkey(FakeUser32(), spec)
        self.assertEqual(listener.failed_custom_entry_indexes(), (2,))
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_shortcut_keys test_app.HotkeyParsingTests test_app.HotkeyRegistrationFailureTests`
Expected: ERROR — `ModuleNotFoundError: No module named 'shortcut_keys'`.

- [ ] **Step 3: Write `companion/shortcut_keys.py`**

```python
"""Turning a key press into a shortcut FX.palette can register with Windows.

Capture reads the Windows virtual-key code Qt reports with each key press
(`QKeyEvent.nativeVirtualKey`) -- the code RegisterHotKey itself takes, so it is right on
any keyboard layout: a pt-BR AltGr combination arrives as Ctrl+Alt plus the key's own code.
Offscreen and for synthetic events that code is 0, and the Qt key is mapped instead.
"""

from __future__ import annotations

from PySide6 import QtCore

VK_BACK, VK_TAB, VK_ESCAPE, VK_SPACE, VK_DELETE = 0x08, 0x09, 0x1B, 0x20, 0x2E

# Shift, Ctrl, Alt, Win -- generic and left/right. Pressed alone they only build a combination.
MODIFIER_VKS = frozenset({0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5})

PUNCTUATION_KEY_NAMES = {
    0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".",
    0xBF: "/", 0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
}

# Keys beyond today's parser: the numpad, plus the two extra keys of ABNT2 (pt-BR) and ISO
# keyboards. Names avoid "+", the separator.
EXTRA_KEY_NAMES = {
    **{0x60 + digit: f"Num{digit}" for digit in range(10)},
    0x6A: "NumMultiply", 0x6B: "NumAdd", 0x6D: "NumSubtract", 0x6E: "NumDecimal", 0x6F: "NumDivide",
    0xC1: "AbntC1", 0xE2: "Oem102",
}
EXTRA_KEY_VKS = {name.lower(): vk for vk, name in EXTRA_KEY_NAMES.items()}


def key_name(vk: int) -> str | None:
    """The name parse_hotkey_shortcut reads for this virtual key; None if it can't end a hotkey."""
    if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x70 + 1}"
    if vk == VK_SPACE:
        return "Space"
    return PUNCTUATION_KEY_NAMES.get(vk) or EXTRA_KEY_NAMES.get(vk)


def shortcut_text(vk: int, *, ctrl: bool = False, alt: bool = False, shift: bool = False,
                  win: bool = False) -> str | None:
    """'Ctrl+Alt+Shift+Win+Key', modifiers in that order; None when the key can't be registered."""
    name = key_name(vk)
    if name is None:
        return None
    held = [label for label, on in (("Ctrl", ctrl), ("Alt", alt), ("Shift", shift), ("Win", win)) if on]
    return "+".join(held + [name])


def _qt(name: str) -> int:
    return int(getattr(QtCore.Qt.Key, name).value)


_QT_KEY_VKS = {
    _qt("Key_Space"): VK_SPACE, _qt("Key_Escape"): VK_ESCAPE, _qt("Key_Backspace"): VK_BACK,
    _qt("Key_Delete"): VK_DELETE, _qt("Key_Tab"): VK_TAB, _qt("Key_Backtab"): VK_TAB,
    _qt("Key_Shift"): 0x10, _qt("Key_Control"): 0x11, _qt("Key_Alt"): 0x12, _qt("Key_Meta"): 0x5B,
    _qt("Key_Semicolon"): 0xBA, _qt("Key_Equal"): 0xBB, _qt("Key_Comma"): 0xBC,
    _qt("Key_Minus"): 0xBD, _qt("Key_Period"): 0xBE, _qt("Key_Slash"): 0xBF,
    _qt("Key_QuoteLeft"): 0xC0, _qt("Key_BracketLeft"): 0xDB, _qt("Key_Backslash"): 0xDC,
    _qt("Key_BracketRight"): 0xDD, _qt("Key_Apostrophe"): 0xDE,
}
_QT_KEYPAD_VKS = {
    _qt("Key_Asterisk"): 0x6A, _qt("Key_Plus"): 0x6B, _qt("Key_Minus"): 0x6D,
    _qt("Key_Period"): 0x6E, _qt("Key_Slash"): 0x6F,
}


def vk_from_qt_key(key: int, *, keypad: bool = False) -> int | None:
    """The virtual key for a Qt key, for events that carry no native code."""
    key = int(key)
    if keypad:
        if _qt("Key_0") <= key <= _qt("Key_9"):
            return 0x60 + key - _qt("Key_0")
        if key in _QT_KEYPAD_VKS:
            return _QT_KEYPAD_VKS[key]
    if _qt("Key_A") <= key <= _qt("Key_Z") or _qt("Key_0") <= key <= _qt("Key_9"):
        return key  # Qt's codes for these are ASCII, the same as the virtual keys
    if _qt("Key_F1") <= key <= _qt("Key_F24"):
        return 0x70 + key - _qt("Key_F1")
    return _QT_KEY_VKS.get(key)


class ShortcutKeyFilter(QtCore.QObject):
    """While a row is capturing, every key press on the window goes to the view-model --
    Tab and Shift+Tab included, so capturing never moves focus."""

    def __init__(self, view_model, parent=None):
        super().__init__(parent)
        self._view_model = view_model

    def eventFilter(self, watched, event) -> bool:
        if event.type() != QtCore.QEvent.Type.KeyPress or not self._view_model.capturing:
            return False
        modifiers = event.modifiers()
        Mod = QtCore.Qt.KeyboardModifier
        vk = int(event.nativeVirtualKey()) or vk_from_qt_key(event.key(), keypad=bool(modifiers & Mod.KeypadModifier))
        self._view_model.handle_key(
            vk or 0,
            ctrl=bool(modifiers & Mod.ControlModifier),
            alt=bool(modifiers & Mod.AltModifier),
            shift=bool(modifiers & Mod.ShiftModifier),
            win=bool(modifiers & Mod.MetaModifier),
        )
        return True


def install_shortcut_capture(window, view_model) -> ShortcutKeyFilter:
    """Route the window's key presses to `view_model` whenever it is capturing."""
    key_filter = ShortcutKeyFilter(view_model, window)
    window.installEventFilter(key_filter)
    return key_filter
```

- [ ] **Step 4: Teach `app.py` the new keys and report refused entries** (exact-match edits, CRLF kept):
  - Import, next to `from settings_view_models import ...`: `import shortcut_keys`.
  - After `MOD_NOREPEAT = 0x4000` add `MOD_WIN = 0x0008`.
  - In `HOTKEY_MODIFIER_NAMES` add `    "win": MOD_WIN,` after `"shift": MOD_SHIFT,`.
  - In `parse_hotkey_shortcut`, after the `elif key_name in HOTKEY_PUNCTUATION_VKS:` branch add:

```python
    elif key_name in shortcut_keys.EXTRA_KEY_VKS:
        vk = shortcut_keys.EXTRA_KEY_VKS[key_name]
```

  - `hotkey_spec_to_pynput` becomes (return type `str | None`): add `if spec.modifiers & MOD_WIN: parts.append("<cmd>")` after the Shift line, and replace the final `else: parts.append(chr(spec.vk).lower())` with

```python
    elif 0x30 <= spec.vk <= 0x39 or 0x41 <= spec.vk <= 0x5A:
        parts.append(chr(spec.vk).lower())
    else:
        return None  # numpad / ABNT keys: pynput has no name for them
```

  - In `HotkeyListener._fallback_bindings`, replace the custom loop body with

```python
            if spec.callback_name == "custom_action":
                combination = hotkey_spec_to_pynput(spec)
                if combination is not None:
                    bindings[combination] = lambda spec=spec: self._schedule_dispatch(spec)
```

  - Before `def load_custom_hotkey_specs` add `CUSTOM_HOTKEY_START_ID = 100  # custom spec id = this + the entry's position in "hotkeys"` and change its default to `start_id: int = CUSTOM_HOTKEY_START_ID`.
  - `HotkeyListener.__init__`: after `self._registration_failures: list[str] = []` add `        self._failed_spec_ids: set[int] = set()`.
  - `start()`: after `self._registration_failures.clear()` add `        self._failed_spec_ids.clear()`.
  - `_register_native_hotkey`: after `self._registration_failures.append(spec.name)` add `        self._failed_spec_ids.add(spec.id)`.
  - After `reload()` add:

```python
    def failed_custom_entry_indexes(self) -> tuple[int, ...]:
        """Positions, in the saved "hotkeys" list, of the entries Windows refused to register."""
        return tuple(sorted(spec_id - CUSTOM_HOTKEY_START_ID for spec_id in self._failed_spec_ids
                            if spec_id >= CUSTOM_HOTKEY_START_ID))
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_shortcut_keys test_app`
Expected: OK.

- [ ] **Step 6: Commit**

```bash
git add companion/shortcut_keys.py companion/app.py companion/tests/test_shortcut_keys.py companion/tests/test_app.py
git commit -m "feat(shortcuts): capture keys by virtual-key code; Win, numpad and ABNT keys; report refused hotkeys"
```

---

### Task 2: The Shortcuts view-model

**Files:**
- Modify: `companion/settings_view_models.py`
- Test: `companion/tests/test_settings_view_models.py`

**Interfaces:**
- Consumes: `shortcut_keys.shortcut_text`, `MODIFIER_VKS`, `VK_ESCAPE`, `VK_BACK`, `VK_DELETE` (Task 1).
- Produces:
  - `SettingsServices` gains: `premiere_labels() -> list[dict]` (`name`, `labelIndex`), `alias_entries() -> list[dict]` (`alias`, `target`), `catalog_items() -> list[dict]` (`type`, `name`, `category`), `hotkey_entries() -> list[dict]`, `save_hotkey_entries(entries: list[dict]) -> None`, `reload_hotkeys() -> tuple[int, ...]` (positions Windows refused), `premiere_shortcut_conflicts() -> dict`, `parse_shortcut(text: str) -> object | None`, `normalize(text: str) -> str`.
  - `action_key(action) -> str`, `build_shortcut_catalog(services) -> tuple[list[dict], dict[str, dict]]`, `ASSIGNED_ONLY = "__assigned__"`.
  - `ShortcutCatalogModel` roles `key, name, category, shortcut, assigned, shortcutEnabled, rowState ("", "error", "warning"), message`; `rows() -> list[dict]`.
  - `ShortcutsViewModel(services, parent=None, save_delay_ms=300)`: Qt properties `model`, `categories`, `categoryIndex`, `query`, `capturing`, `capturingKey`, `summary`; slots `refresh()`, `set_query(str)`, `set_category(str)`, `begin_capture(str)`, `cancel_capture()`, `assign(str key, str shortcut)`, `clear_shortcut(str)`, `set_enabled(str, bool)`; methods `handle_key(vk, *, ctrl, alt, shift, win)`, `flush(register=True)`; Python property `save_pending`.

- [ ] **Step 1: Write the failing tests** — in `companion/tests/test_settings_view_models.py`, change the import line to

```python
from settings_view_models import ASSIGNED_ONLY, GeneralSettingsViewModel, ShortcutsViewModel
```

extend `FakeSettingsServices` (keep everything it has; `translate` changes so formatted messages can be checked — with no kwargs it still returns the bare key):

```python
    FAKE_KEYS = ({chr(c) for c in range(ord("A"), ord("Z") + 1)} | {str(d) for d in range(10)}
                 | {f"F{n}" for n in range(1, 25)} | {"Space", "Num5", "NumAdd"})

    def __init__(self):
        self.language = "en"
        self.prefs = {"animations": True, "reconstructEasing": True}
        self.startup = False
        self.startup_allowed = True
        self.calls = []
        self.labels = [{"name": "Violet", "labelIndex": 0}, {"name": "Iris", "labelIndex": 1}]
        self.aliases = [{"alias": "gb", "target": "Gaussian Blur"}]
        self.items = [
            {"type": "video", "name": "Gaussian Blur", "category": "Blur & Sharpen"},
            {"type": "audio", "name": "DeNoise", "category": "Noise Reduction"},
            {"type": "transition_video", "name": "Cross Dissolve", "category": "Dissolve"},
            {"type": "preset", "name": "Warm Glow", "category": "Presets"},
            {"type": "project_item", "name": "Interview A"},
        ]
        self.hotkeys = []
        self.premiere = {}
        self.refused_positions = ()

    # ... current_language, set_language, load_preferences, save_preferences,
    #     startup_enabled, set_startup_enabled unchanged ...

    def premiere_labels(self):
        return list(self.labels)

    def alias_entries(self):
        return list(self.aliases)

    def catalog_items(self):
        return list(self.items)

    def hotkey_entries(self):
        return [dict(entry) for entry in self.hotkeys]

    def save_hotkey_entries(self, entries):
        self.calls.append(("save_hotkey_entries", [entry["shortcut"] for entry in entries]))
        self.hotkeys = [dict(entry) for entry in entries]

    def reload_hotkeys(self):
        self.calls.append(("reload_hotkeys",))
        return tuple(self.refused_positions)

    def premiere_shortcut_conflicts(self):
        return dict(self.premiere)

    def parse_shortcut(self, text):
        parts = [part for part in str(text or "").split("+") if part]
        if not parts or parts[-1] not in self.FAKE_KEYS:
            return None
        if any(part not in ("Ctrl", "Alt", "Shift", "Win") for part in parts[:-1]):
            return None
        return tuple(sorted(parts[:-1])), parts[-1]

    def normalize(self, text):
        return " ".join(str(text or "").lower().split())

    def translate(self, key, **kwargs):
        if not kwargs:
            return key
        return key + "|" + "|".join(f"{name}={value}" for name, value in sorted(kwargs.items()))
```

and append:

```python
class ShortcutsViewModelTests(unittest.TestCase):
    def setUp(self):
        self.services = FakeSettingsServices()
        self.vm = ShortcutsViewModel(self.services)

    def rows(self):
        return self.vm.model.rows()

    def names(self):
        return [row["name"] for row in self.rows()]

    def key(self, name):
        return next(row["key"] for row in self.rows() if row["name"] == name)

    def row(self, name):
        return next(row for row in self.rows() if row["name"] == name)

    def test_catalog_matches_todays_editor(self):
        self.assertEqual(sorted(self.names()), sorted([
            "shortcut_action_open_palette", "shortcut_action_nest", "label_select_group", "Violet", "Iris",
            "gb", "Gaussian Blur", "DeNoise", "Cross Dissolve", "Warm Glow"]))
        self.assertEqual(self.row("gb")["category"], "shortcuts_cat_aliases")
        self.assertEqual(self.vm.summary, "shortcuts_summary|assigned=0|count=10")

    def test_sorted_by_category_then_name(self):
        self.assertEqual(self.names(), [
            "gb", "DeNoise", "shortcut_action_nest", "shortcut_action_open_palette", "Iris",
            "label_select_group", "Violet", "Warm Glow", "Cross Dissolve", "Gaussian Blur"])

    def test_orphaned_shortcut_kept_under_custom_and_project_items_dropped(self):
        self.services.hotkeys = [
            {"name": "Old alias", "shortcut": "F14", "action": {"type": "apply_search", "query": "zz"}},
            {"name": "Interview", "shortcut": "F15", "action": {"type": "apply_search", "query": "Interview A"}},
        ]
        self.vm.refresh()
        self.assertEqual(self.row("Old alias")["category"], "shortcuts_cat_custom")
        self.assertEqual(self.row("Old alias")["shortcut"], "F14")
        self.assertNotIn("Interview", self.names())

    def test_search_needs_every_token_across_name_category_and_description(self):
        self.vm.set_query("blur gauss")
        self.assertEqual(self.names(), ["gb", "Gaussian Blur"])  # the alias matches through its target
        self.vm.set_query("sharpen")  # the effect's own category (its description)
        self.assertEqual(self.names(), ["Gaussian Blur"])
        self.vm.set_query("")
        self.assertEqual(len(self.rows()), 10)

    def test_category_filter_and_assigned_only(self):
        codes = [entry["code"] for entry in self.vm.categories]
        self.assertEqual(codes[0], "")
        self.assertEqual(codes[-1], ASSIGNED_ONLY)
        self.vm.set_category("labels")
        self.assertEqual(self.names(), ["Iris", "label_select_group", "Violet"])
        self.assertEqual(self.vm.categoryIndex, codes.index("labels"))
        self.vm.set_category("")
        self.vm.assign(self.key("DeNoise"), "F13")
        self.vm.set_category(ASSIGNED_ONLY)
        self.assertEqual(self.names(), ["DeNoise"])

    def test_captured_combination_is_assigned_and_saved_after_the_delay(self):
        key = self.key("Gaussian Blur")
        self.vm.begin_capture(key)
        self.assertTrue(self.vm.capturing)
        self.assertEqual(self.vm.capturingKey, key)
        self.vm.handle_key(0x7C, ctrl=True, alt=False, shift=False, win=False)
        self.assertFalse(self.vm.capturing)
        self.assertEqual(self.row("Gaussian Blur")["shortcut"], "Ctrl+F13")
        self.assertEqual(self.services.calls, [])
        self.assertTrue(self.vm.save_pending)
        self.vm.flush()
        self.assertEqual(self.services.calls, [("save_hotkey_entries", ["Ctrl+F13"]), ("reload_hotkeys",)])
        self.assertEqual(self.services.hotkeys, [{
            "name": "Gaussian Blur", "shortcut": "Ctrl+F13", "enabled": True, "requiresPremiereFocus": True,
            "action": {"type": "apply_search", "query": "Gaussian Blur"}}])
        self.assertFalse(self.vm.save_pending)

    def test_quick_edits_coalesce_into_one_save(self):
        self.vm.assign(self.key("DeNoise"), "F13")
        self.vm.assign(self.key("Cross Dissolve"), "F14")
        self.vm.flush()
        self.assertEqual(self.services.calls, [("save_hotkey_entries", ["F13", "F14"]), ("reload_hotkeys",)])
        self.assertEqual(self.vm.summary, "shortcuts_summary|assigned=2|count=10")

    def test_a_modifier_alone_keeps_capturing(self):
        self.vm.begin_capture(self.key("DeNoise"))
        self.vm.handle_key(0x11, ctrl=True, alt=False, shift=False, win=False)
        self.assertTrue(self.vm.capturing)

    def test_escape_cancels_and_backspace_clears(self):
        key = self.key("DeNoise")
        self.vm.assign(key, "F13")
        self.vm.begin_capture(key)
        self.vm.handle_key(0x1B, ctrl=False, alt=False, shift=False, win=False)
        self.assertFalse(self.vm.capturing)
        self.assertEqual(self.row("DeNoise")["shortcut"], "F13")
        self.vm.begin_capture(key)
        self.vm.handle_key(0x08, ctrl=False, alt=False, shift=False, win=False)
        self.assertFalse(self.row("DeNoise")["assigned"])
        self.assertEqual(self.row("DeNoise")["shortcut"], "")

    def test_a_key_that_cannot_be_a_hotkey_is_red_and_not_saved(self):
        self.vm.begin_capture(self.key("DeNoise"))
        self.vm.handle_key(0x09, ctrl=False, alt=False, shift=True, win=False)  # Shift+Tab
        row = self.row("DeNoise")
        self.assertEqual((row["rowState"], row["message"]), ("error", "shortcuts_invalid"))
        self.assertFalse(row["assigned"])
        self.assertFalse(self.vm.save_pending)

    def test_reserved_combinations_are_refused(self):
        self.vm.assign(self.key("DeNoise"), "Ctrl+Q")
        row = self.row("DeNoise")
        self.assertEqual(row["rowState"], "error")
        self.assertEqual(row["message"], "shortcuts_reserved|owner=shortcuts_reserved_quit|shortcut=Ctrl+Q")
        self.assertFalse(row["assigned"])
        self.vm.assign(self.key("DeNoise"), "Ctrl+Space")
        self.assertIn("owner=shortcuts_reserved_palette", self.row("DeNoise")["message"])
        self.assertFalse(self.vm.save_pending)

    def test_a_combination_used_by_another_action_names_it(self):
        self.vm.assign(self.key("Gaussian Blur"), "F13")
        self.vm.flush()
        self.vm.assign(self.key("Cross Dissolve"), "F13")
        row = self.row("Cross Dissolve")
        self.assertEqual(row["message"], "shortcuts_duplicate|name=Gaussian Blur|shortcut=F13")
        self.assertFalse(row["assigned"])
        self.assertFalse(self.vm.save_pending)

    def test_a_premiere_collision_is_saved_with_a_warning(self):
        self.services.premiere = {self.services.parse_shortcut("Ctrl+K"): ("Add Edit", "Razor")}
        self.vm.refresh()
        self.vm.assign(self.key("DeNoise"), "Ctrl+K")
        row = self.row("DeNoise")
        self.assertTrue(row["assigned"])
        self.assertEqual(row["rowState"], "warning")
        self.assertEqual(row["message"], "shortcuts_premiere_conflict|commands=Add Edit, Razor")
        self.assertTrue(self.vm.save_pending)

    def test_a_combination_windows_refuses_shows_on_its_row(self):
        self.vm.assign(self.key("DeNoise"), "F13")
        self.vm.assign(self.key("Cross Dissolve"), "F14")
        self.services.refused_positions = (1,)
        self.vm.flush()
        self.assertEqual(self.row("Cross Dissolve")["rowState"], "error")
        self.assertEqual(self.row("Cross Dissolve")["message"], "shortcuts_register_failed")
        self.assertEqual(self.row("DeNoise")["rowState"], "")

    def test_the_enable_switch_saves(self):
        key = self.key("DeNoise")
        self.vm.assign(key, "F13")
        self.vm.flush()
        self.vm.set_enabled(key, False)
        self.assertFalse(self.row("DeNoise")["shortcutEnabled"])
        self.vm.flush()
        self.assertFalse(self.services.hotkeys[0]["enabled"])

    def test_refresh_keeps_the_search_and_writes_a_pending_save_first(self):
        self.vm.set_query("blur")
        self.vm.assign(self.key("Gaussian Blur"), "F13")
        self.vm.refresh()
        self.assertEqual(self.names(), ["gb", "Gaussian Blur"])
        self.assertEqual(self.row("Gaussian Blur")["shortcut"], "F13")
        self.assertEqual(self.services.calls[0], ("save_hotkey_entries", ["F13"]))

    def test_flush_without_register_only_writes(self):
        self.vm.assign(self.key("DeNoise"), "F13")
        self.vm.flush(register=False)
        self.assertEqual(self.services.calls, [("save_hotkey_entries", ["F13"])])
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_settings_view_models`
Expected: ERROR — `ImportError: cannot import name 'ASSIGNED_ONLY'`.

- [ ] **Step 3: Implement** — in `companion/settings_view_models.py`, add `import json` and `from shortcut_keys import MODIFIER_VKS, VK_BACK, VK_DELETE, VK_ESCAPE, shortcut_text` to the imports, extend the `SettingsServices` protocol:

```python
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
```

and append:

```python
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


class ShortcutCatalogModel(QtCore.QAbstractListModel):
    """The visible command rows for the QML list; the view-model decides what they say."""

    _ROLES = ("key", "name", "category", "shortcut", "assigned", "shortcutEnabled", "rowState", "message")
    _ROLE_IDS = {QtCore.Qt.ItemDataRole.UserRole + 1 + index: name for index, name in enumerate(_ROLES)}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[dict] = []
        self._index_by_key: dict[str, int] = {}

    def rowCount(self, parent=QtCore.QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        name = self._ROLE_IDS.get(role)
        return self._rows[index.row()][name] if name else None

    def roleNames(self) -> dict:
        return {role: name.encode() for role, name in self._ROLE_IDS.items()}

    def set_rows(self, rows: list[dict]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self._index_by_key = {row["key"]: index for index, row in enumerate(self._rows)}
        self.endResetModel()

    def update_row(self, row: dict) -> None:
        index = self._index_by_key.get(row["key"])
        if index is not None and self._rows[index] != row:
            self._rows[index] = row
            model_index = self.index(index)
            self.dataChanged.emit(model_index, model_index)

    def rows(self) -> list[dict]:
        return [dict(row) for row in self._rows]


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
        self._reserved = {
            services.parse_shortcut("Ctrl+Space"): translate("shortcuts_reserved_palette"),
            services.parse_shortcut("Ctrl+Q"): translate("shortcuts_reserved_quit"),
        }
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_settings_view_models`
Expected: all General and Shortcuts tests OK.

- [ ] **Step 5: Commit**

```bash
git add companion/settings_view_models.py companion/tests/test_settings_view_models.py
git commit -m "feat(shortcuts): add the Shortcuts view-model - catalog, capture, inline validation, debounced save"
```

---

### Task 3: The Shortcuts section in QML

**Files:**
- Create: `companion/qml/TextField.qml`, `companion/qml/ShortcutRow.qml`, `companion/qml/ShortcutsSection.qml`
- Modify: `companion/qml/SectionPage.qml`, `companion/qml/AppWindow.qml`
- Test: `companion/tests/test_app_window_qml.py`

**Interfaces:**
- Consumes: the `shortcuts` context property (`ShortcutsViewModel`, Task 2); `install_shortcut_capture` (Task 1); `Keycap`, `Switch`, `Select` (Plan A).
- Produces: `SectionPage.fillsHeight`; objectNames `shortcutsSection`, `shortcutSearch`, `shortcutCategory`, `shortcutList`, `shortcutSummary`, per row `shortcutCell`, `capturePrompt`, `rowMessage`, `enableSwitch`.

- [ ] **Step 1: Write the failing QML tests** — in `companion/tests/test_app_window_qml.py`:
  - `AppWindowShellTests.context` builds both view-models from one fake:

```python
    def context(self):
        from settings_view_models import GeneralSettingsViewModel, ShortcutsViewModel
        from test_settings_view_models import FakeSettingsServices
        self.services = FakeSettingsServices()
        self.general = GeneralSettingsViewModel(self.services)
        self.shortcuts = ShortcutsViewModel(self.services)
        return {"general": self.general, "shortcuts": self.shortcuts}
```

  - In `setUp`, after `self.window = self.host.load_app_window(self.context())`, add

```python
        from shortcut_keys import install_shortcut_capture
        install_shortcut_capture(self.window, self.shortcuts)
```

  - Move `_find_in` and `_click` from `GeneralSectionTests` up into `AppWindowShellTests` (unchanged), and append:

```python
class ShortcutsSectionTests(AppWindowShellTests):
    """The shell tests rerun (they expect General first, so each test here opens Shortcuts
    itself), plus the Shortcuts section's own."""

    def _open(self):
        self.window.showSection("shortcuts")
        self._settle(0.1)

    def _row(self, name):
        def walk(item):
            for child in item.childItems():
                if child.property("key") is not None and child.property("name") == name:
                    return child
                found = walk(child)
                if found is not None:
                    return found
            return None
        return walk(self._find("shortcutList"))

    def _search(self, text):
        self._find("shortcutSearch").setProperty("text", text)
        self._settle(0.05)

    def _click_in(self, parent, name):
        from PySide6 import QtTest
        item = self._find_in(parent, name)
        center = item.mapToScene(QtCore.QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QtTest.QTest.mouseClick(self.window, QtCore.Qt.MouseButton.LeftButton,
                                QtCore.Qt.KeyboardModifier.NoModifier, center)
        self._settle(0.05)

    def _key(self, key, modifiers=QtCore.Qt.KeyboardModifier.NoModifier):
        from PySide6 import QtTest
        QtTest.QTest.keyClick(self.window, key, modifiers)
        self._settle(0.05)

    def test_lists_every_command_and_the_summary(self):
        self._open()
        self.assertEqual(self._find("shortcutList").property("count"), 10)
        self.assertEqual(self._find("shortcutSummary").property("text"), "shortcuts_summary|assigned=0|count=10")

    def test_typing_in_search_filters_the_list(self):
        self._open()
        self._search("sharpen")
        self.assertEqual(self._find("shortcutList").property("count"), 1)

    def test_clicking_the_shortcut_cell_captures_ctrl_f13(self):
        self._open()
        self._search("sharpen")
        row = self._row("Gaussian Blur")
        self._click_in(row, "shortcutCell")
        self.assertTrue(self.shortcuts.capturing)
        self.assertTrue(self._find_in(row, "capturePrompt").isVisible())
        self._key(QtCore.Qt.Key.Key_F13, QtCore.Qt.KeyboardModifier.ControlModifier)
        self.assertFalse(self.shortcuts.capturing)
        shortcut = next(r["shortcut"] for r in self.shortcuts.model.rows() if r["name"] == "Gaussian Blur")
        self.assertEqual(shortcut, "Ctrl+F13")

    def test_enter_on_the_selected_row_starts_capture(self):
        self._open()
        self._search("sharpen")
        view = self._find("shortcutList")
        view.setProperty("currentIndex", 0)
        view.forceActiveFocus()
        self.window.requestActivate()
        self._settle(0.05)
        self._key(QtCore.Qt.Key.Key_Return)
        self.assertTrue(self.shortcuts.capturing)

    def test_shift_tab_while_capturing_does_not_move_focus(self):
        self._open()
        self._search("sharpen")
        self._click_in(self._row("Gaussian Blur"), "shortcutCell")
        focused = self.window.activeFocusItem()
        self._key(QtCore.Qt.Key.Key_Backtab, QtCore.Qt.KeyboardModifier.ShiftModifier)
        self.assertIs(self.window.activeFocusItem(), focused)
        self.assertFalse(self.shortcuts.capturing)

    def test_escape_cancels_capture(self):
        self._open()
        self._search("sharpen")
        self._click_in(self._row("Gaussian Blur"), "shortcutCell")
        self._key(QtCore.Qt.Key.Key_Escape)
        self.assertFalse(self.shortcuts.capturing)
        self.assertFalse(self._row("Gaussian Blur").property("assigned"))

    def test_a_problem_shows_under_the_row(self):
        self._open()
        self._search("sharpen")
        key = self._row("Gaussian Blur").property("key")
        self.shortcuts.assign(key, "Ctrl+Q")
        self._settle(0.05)
        message = self._find_in(self._row("Gaussian Blur"), "rowMessage")
        self.assertTrue(message.isVisible())
        self.assertIn("shortcuts_reserved", message.property("text"))

    def test_the_enable_switch_appears_once_assigned(self):
        self._open()
        self._search("sharpen")
        key = self._row("Gaussian Blur").property("key")
        self.assertFalse(self._find_in(self._row("Gaussian Blur"), "enableSwitch").isVisible())
        self.shortcuts.assign(key, "F13")
        self._settle(0.05)
        self._click_in(self._row("Gaussian Blur"), "enableSwitch")
        self.assertFalse(self._row("Gaussian Blur").property("shortcutEnabled"))
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_app_window_qml`
Expected: the `ShortcutsSectionTests` fail (`shortcutList` not found → `AttributeError: 'NoneType'`); the shell and General tests pass.

- [ ] **Step 3: Let a page hand its height to a section** — `companion/qml/SectionPage.qml` becomes:

```qml
import QtQuick
import "."

// One section: its header, then its content in a column, scrolling when it is taller than
// the window. A section with its own scrolling list sets fillsHeight and gets the page's
// remaining height instead.
Flickable {
    id: page
    property string title
    property string description
    property bool fillsHeight: false
    default property alias content: body.data

    clip: true
    interactive: !fillsHeight
    contentWidth: width
    contentHeight: column.implicitHeight + 2 * Theme.spaceXl
    boundsBehavior: Flickable.StopAtBounds

    Column {
        id: column
        x: Theme.spaceXl + Theme.spaceMd
        y: Theme.spaceXl
        width: page.width - 2 * x
        spacing: Theme.spaceLg
        SectionHeader { id: header; width: parent.width; title: page.title; description: page.description }
        Column {
            id: body
            width: parent.width
            spacing: Theme.spaceLg
            height: page.fillsHeight
                    ? page.height - 2 * Theme.spaceXl - header.height - column.spacing
                    : implicitHeight
        }
    }
}
```

- [ ] **Step 4: Create the controls and the section**

`companion/qml/TextField.qml`:

```qml
import QtQuick
import "."

// A single-line text box on the app window's surfaces.
Rectangle {
    id: field
    property alias text: input.text
    property string placeholder
    signal accepted()
    signal downPressed()
    function takeFocus() { input.forceActiveFocus() }

    implicitWidth: 240
    implicitHeight: 32
    radius: Theme.radiusSm + 1
    color: Theme.surfaceOverlay
    border.color: input.activeFocus ? Theme.accent : Theme.border

    TextInput {
        id: input
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceMd
        anchors.rightMargin: Theme.spaceMd
        verticalAlignment: TextInput.AlignVCenter
        color: Theme.text
        selectionColor: Theme.accent
        font.family: Theme.fontFamily
        font.pixelSize: Theme.sizeBody
        clip: true
        onAccepted: field.accepted()
        Keys.onDownPressed: field.downPressed()
    }
    Text {
        anchors.fill: input
        verticalAlignment: Text.AlignVCenter
        visible: input.text.length === 0
        text: field.placeholder
        color: Theme.textFaint
        elide: Text.ElideRight
        font: input.font
    }
}
```

`companion/qml/ShortcutRow.qml`:

```qml
import QtQuick
import "."

// One command: name and category, its shortcut as keycaps (or the capture prompt), the enable
// switch once assigned, and a red or amber note underneath when there is one.
Rectangle {
    id: row
    required property int index
    required property string key
    required property string name
    required property string category
    required property string shortcut
    required property bool assigned
    required property bool shortcutEnabled
    required property string rowState
    required property string message

    readonly property bool capturing: shortcuts.capturingKey === key

    width: ListView.view ? ListView.view.width : 0
    height: message.length > 0 ? 58 : 44
    radius: Theme.radiusSm
    // The keyboard's row, shown only while the list has focus -- not a selection on open.
    color: ListView.isCurrentItem && ListView.view.activeFocus ? Theme.surfaceOverlay : "transparent"

    MouseArea {
        anchors.fill: parent
        onClicked: {
            row.ListView.view.currentIndex = row.index
            row.ListView.view.forceActiveFocus()
        }
    }

    Column {
        anchors.left: parent.left; anchors.leftMargin: Theme.spaceMd
        anchors.right: trailing.left; anchors.rightMargin: Theme.spaceMd
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        Row {
            width: parent.width
            spacing: Theme.spaceSm
            Text {
                id: nameText
                width: Math.min(implicitWidth, parent.width - categoryText.width - parent.spacing)
                text: row.name; color: Theme.text; elide: Text.ElideRight
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
            }
            Text {
                id: categoryText
                anchors.baseline: nameText.baseline
                text: row.category; color: Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
            }
        }
        Text {
            objectName: "rowMessage"
            visible: row.message.length > 0
            width: parent.width
            text: row.message; elide: Text.ElideRight
            color: row.rowState === "error" ? Theme.danger : Theme.warning
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
    }

    Row {
        id: trailing
        anchors.right: parent.right; anchors.rightMargin: Theme.spaceMd
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.spaceMd

        Rectangle {
            objectName: "shortcutCell"
            width: 176; height: 28
            radius: Theme.radiusSm
            color: row.capturing ? Theme.surfaceOverlay : "transparent"
            border.color: row.capturing ? Theme.accent : (cellArea.containsMouse ? Theme.border : "transparent")

            Row {
                anchors.right: parent.right; anchors.rightMargin: Theme.spaceSm
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.spaceXs
                visible: !row.capturing && row.assigned
                opacity: row.shortcutEnabled ? 1 : 0.45
                Repeater {
                    model: row.shortcut.length > 0 ? row.shortcut.split("+") : []
                    delegate: Keycap { required property string modelData; key: modelData }
                }
            }
            Text {
                visible: !row.capturing && !row.assigned
                anchors.right: parent.right; anchors.rightMargin: Theme.spaceSm
                anchors.verticalCenter: parent.verticalCenter
                text: "—"; color: Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
            }
            Text {
                objectName: "capturePrompt"
                visible: row.capturing
                anchors.centerIn: parent
                text: i18n.t("shortcuts_press_keys") + i18n.retranslate
                color: Theme.accent
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeSmall
            }
            MouseArea {
                id: cellArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    row.ListView.view.currentIndex = row.index
                    shortcuts.begin_capture(row.key)
                }
            }
        }

        Item {
            width: 36; height: 20
            anchors.verticalCenter: parent.verticalCenter
            Switch {
                objectName: "enableSwitch"
                visible: row.assigned
                checked: row.shortcutEnabled
                onToggled: (on) => shortcuts.set_enabled(row.key, on)
            }
        }
    }
}
```

`companion/qml/ShortcutsSection.qml`:

```qml
import QtQuick
import "."

Item {
    objectName: "shortcutsSection"
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0

    Row {
        id: filters
        width: parent.width
        spacing: Theme.spaceMd
        TextField {
            objectName: "shortcutSearch"
            width: parent.width - categorySelect.width - parent.spacing
            placeholder: i18n.t("shortcuts_search_placeholder") + i18n.retranslate
            text: shortcuts.query
            onTextChanged: shortcuts.set_query(text)
            onDownPressed: list.forceActiveFocus()
        }
        Select {
            id: categorySelect
            objectName: "shortcutCategory"
            width: 200
            model: shortcuts.categories
            textRole: "label"
            currentIndex: shortcuts.categoryIndex
            onActivated: (index) => {
                shortcuts.set_category(shortcuts.categories[index].code)
                // Activation broke the binding; restore it so a refresh shows up here.
                categorySelect.currentIndex = Qt.binding(() => shortcuts.categoryIndex)
            }
        }
    }

    Text {
        id: hint
        y: filters.height + Theme.spaceSm
        width: parent.width
        wrapMode: Text.WordWrap
        text: i18n.t("shortcuts_hint") + i18n.retranslate
        color: Theme.textFaint
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }

    Rectangle {
        y: hint.y + hint.height + Theme.spaceMd
        width: parent.width
        height: parent.height - y - summary.height - Theme.spaceMd
        radius: Theme.radiusMd
        color: Theme.surfaceRaised
        border.color: Theme.border

        ListView {
            id: list
            objectName: "shortcutList"
            anchors.fill: parent
            anchors.margins: Theme.spaceXs
            clip: true
            model: shortcuts.model
            boundsBehavior: Flickable.StopAtBounds
            keyNavigationEnabled: true
            highlightMoveDuration: 0
            delegate: ShortcutRow {}
            Keys.onReturnPressed: if (currentItem) shortcuts.begin_capture(currentItem.key)
            Keys.onEnterPressed: if (currentItem) shortcuts.begin_capture(currentItem.key)
        }
    }

    Text {
        id: summary
        objectName: "shortcutSummary"
        anchors.bottom: parent.bottom
        text: shortcuts.summary
        color: Theme.textFaint
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }
}
```

In `companion/qml/AppWindow.qml`, the `page_shortcuts` `SectionPage` gets `fillsHeight: true` and its placeholder `Text { ... section_coming_soon ... }` is replaced by `ShortcutsSection {}`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_app_window_qml`
Expected: OK, zero QML warnings (`test_loads_without_warnings_next_to_the_palette` reruns in every subclass).

- [ ] **Step 6: Commit**

```bash
git add companion/qml/TextField.qml companion/qml/ShortcutRow.qml companion/qml/ShortcutsSection.qml companion/qml/SectionPage.qml companion/qml/AppWindow.qml companion/tests/test_app_window_qml.py
git commit -m "feat(app-window): add the Shortcuts section - search, filter, capture, inline notes"
```

---

### Task 4: Wire it into the app

**Files:**
- Modify: `companion/app.py`
- Test: `companion/tests/test_palette_boot.py`

**Interfaces:**
- Consumes: everything above; `load_premiere_label_preferences`, `load_alias_entries`, `load_custom_hotkey_entries`, `save_custom_hotkey_entries`, `load_premiere_shortcut_conflicts`, `parse_hotkey_shortcut`, `normalize_search_text`, `HotkeyListener.reload` / `failed_custom_entry_indexes`.
- Produces: `QtEffectPalette.shortcuts_settings` (built on the window's first open), the `shortcuts` context property, capture installed on the window, a pending save written on shutdown.

- [ ] **Step 1: Write the failing boot test** — in `companion/tests/test_palette_boot.py`, before `def test_selection_moves(self):`:

```python
    def test_shortcuts_section_saves_and_reloads_live(self):
        from unittest import mock
        self.palette.show_app_window("shortcuts")
        self._settle(0.1)
        shortcuts = self.palette.shortcuts_settings
        self.assertGreater(shortcuts.model.rowCount(), 0)
        key = shortcuts.model.rows()[0]["key"]
        listener = mock.Mock()
        listener.failed_custom_entry_indexes.return_value = ()
        try:
            with mock.patch.object(app, "save_custom_hotkey_entries") as save, \
                 mock.patch.object(self.palette, "hotkey_listener", listener, create=True):
                shortcuts.assign(key, "Ctrl+Alt+Shift+Win+F24")
                shortcuts.flush()
                save.assert_called_once()   # never the real settings file
                self.assertEqual(save.call_args.args[0][-1]["shortcut"], "Ctrl+Alt+Shift+Win+F24")
                listener.reload.assert_called_once()
        finally:
            shortcuts.refresh()   # back to what the settings file really holds
            self.palette.app_window.hide()
```

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_palette_boot`
Expected: FAIL — `AttributeError: 'QtEffectPalette' object has no attribute 'shortcuts_settings'` (or it is `None`).

- [ ] **Step 2: Wire it** — in `companion/app.py` (exact-match edits, CRLF kept):
  - Imports: `from settings_view_models import GeneralSettingsViewModel, ShortcutsViewModel` and `from shortcut_keys import install_shortcut_capture`.
  - Strings, after `"settings_quit_shortcut"`:

```python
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
    "shortcuts_summary": {"en": "{count} commands · {assigned} assigned", "pt": "{count} comandos · {assigned} atribuídos"},
    "shortcuts_invalid": {"en": "That key can't be used in a shortcut.", "pt": "Essa tecla não pode ser usada em um atalho."},
    "shortcuts_reserved": {"en": "{shortcut} is reserved for {owner}.", "pt": "{shortcut} é reservado para {owner}."},
    "shortcuts_reserved_palette": {"en": "opening the palette", "pt": "abrir a paleta"},
    "shortcuts_reserved_quit": {"en": "quitting FX.palette", "pt": "encerrar o FX.palette"},
    "shortcuts_duplicate": {"en": "{shortcut} is already used by “{name}”.", "pt": "{shortcut} já é usado por “{name}”."},
    "shortcuts_premiere_conflict": {"en": "Also a Premiere shortcut: {commands}", "pt": "Também é atalho do Premiere: {commands}"},
    "shortcuts_register_failed": {"en": "Windows didn't accept this shortcut. Another app may be using it.",
                                  "pt": "O Windows não aceitou este atalho. Outro app pode estar usando."},
```

  - `AppSettingsServices`, after `set_startup_enabled`:

```python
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
        return load_premiere_shortcut_conflicts()

    def parse_shortcut(self, text: str):
        return parse_hotkey_shortcut(text)

    def normalize(self, text: str) -> str:
        return normalize_search_text(text)
```

  - `QtEffectPalette.__init__`: replace `        self.general_settings = GeneralSettingsViewModel(AppSettingsServices(self))` with

```python
        self._settings_services = AppSettingsServices(self)
        self.general_settings = GeneralSettingsViewModel(self._settings_services)
        # Built on the window's first open: it reads every catalog and Premiere's keyboard profile.
        self.shortcuts_settings = None
```

  - `_app_window_context` becomes:

```python
    def _app_window_context(self) -> dict:
        """Section view-models the app window binds to; set before AppWindow.qml loads."""
        self.shortcuts_settings = ShortcutsViewModel(self._settings_services)
        return {"general": self.general_settings, "shortcuts": self.shortcuts_settings}
```

  - In `show_app_window`, replace

```python
        if self.app_window is None:
            self.app_window = self.qml_host.load_app_window(self._app_window_context())
```

with

```python
        if self.app_window is None:
            self.app_window = self.qml_host.load_app_window(self._app_window_context())
            self._shortcut_capture = install_shortcut_capture(self.app_window, self.shortcuts_settings)
        else:
            self.shortcuts_settings.refresh()  # catalogs, aliases or Premiere's profile may have changed
```

  - `on_language_changed`, after the `general.refresh()` block:

```python
        if self.shortcuts_settings is not None:
            self.shortcuts_settings.refresh()
```

  - `shutdown`, first lines:

```python
        if self.shortcuts_settings is not None:
            self.shortcuts_settings.flush(register=False)  # a change made just before quitting
```

- [ ] **Step 3: Run the boot test to verify it passes**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_palette_boot`
Expected: OK.

- [ ] **Step 4: Full suite, lint, render** — `python -m pyflakes companion/*.py companion/tests/*.py && npm run validate` (PASS). Render the Shortcuts section on the real platform with fake services holding realistic data (scratchpad, like `render_general.py`): English and Portuguese, a row capturing, a red row, an amber row, the "Assigned only" filter. Check it against layout E before handing over.

- [ ] **Step 5: Commit**

```bash
git add companion/app.py companion/tests/test_palette_boot.py
git commit -m "feat(app-window): wire the Shortcuts section into the app"
```

---

## After Plan B

Ask the user to try the Shortcuts section from the DEV tray item in their real session, with Premiere open:
- search and the category filter, including "Assigned only";
- capture by click and by Enter; Esc cancels; Backspace clears;
- F13–F24 from a Stream Deck if they have one, and a pt-BR AltGr combination;
- Ctrl+Q refused inline; a duplicate refused naming the other command; a Premiere collision saved with the amber note;
- a new shortcut working in Premiere straight away, with no restart; the enable switch turning it off.

Record the result in `TECHNICAL_PLAN.md`. Then write Plan C (Aliases with the target panel).
