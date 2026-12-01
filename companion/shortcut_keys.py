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
    """While any bound view-model is capturing, every key press on the window goes to it --
    Tab and Shift+Tab included, so capturing never moves focus."""

    def __init__(self, view_model, parent=None):
        super().__init__(parent)
        self._view_models = tuple(view_model) if isinstance(view_model, (list, tuple)) else (view_model,)

    def eventFilter(self, watched, event) -> bool:
        if event.type() != QtCore.QEvent.Type.KeyPress:
            return False
        target = next((vm for vm in self._view_models if getattr(vm, "capturing", False)), None)
        if target is None:
            return False
        modifiers = event.modifiers()
        Mod = QtCore.Qt.KeyboardModifier
        vk = int(event.nativeVirtualKey()) or vk_from_qt_key(event.key(), keypad=bool(modifiers & Mod.KeypadModifier))
        target.handle_key(
            vk or 0,
            ctrl=bool(modifiers & Mod.ControlModifier),
            alt=bool(modifiers & Mod.AltModifier),
            shift=bool(modifiers & Mod.ShiftModifier),
            win=bool(modifiers & Mod.MetaModifier),
        )
        return True


def install_shortcut_capture(window, *view_models) -> ShortcutKeyFilter:
    """Route the window's key presses to whichever view-model is currently capturing."""
    targets = view_models[0] if len(view_models) == 1 else view_models
    key_filter = ShortcutKeyFilter(targets, window)
    window.installEventFilter(key_filter)
    return key_filter
