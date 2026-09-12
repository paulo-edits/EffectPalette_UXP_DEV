"""Key press -> shortcut text, off-host. The Windows virtual-key path is host-tested."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtWidgets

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
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.vm = FakeCapturingViewModel()
        self.filter = shortcut_keys.ShortcutKeyFilter(self.vm)

    def _press(self, key, modifiers=QtCore.Qt.KeyboardModifier.NoModifier):
        event = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key, modifiers)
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
