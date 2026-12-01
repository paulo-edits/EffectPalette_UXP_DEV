"""The native Nest types into Premiere's own "Nested Sequence Name" dialog.

Typing the wanted name there broke in two ways, both reproduced on the real host: with Caps Lock on the
letters came out case-inverted (and the clips on the timeline kept that text while the Project panel,
renamed afterwards by the plugin, looked right), and "~" or "ç" stopped the typing, leaving the dialog
open with half a name. The plugin names the nest and its clips instead, with any characters, so the
dialog is just confirmed. Typing stays only as the fallback for when the plugin cannot be asked.
"""

import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _test_env import ensure_isolated_test_env

ensure_isolated_test_env()

import app
from test_palette_boot import StubAdapter

ENTER = 0x0D


class FillAndConfirmTests(unittest.TestCase):
    def _run(self, *, type_name, name="VFX Shot - TRALALA"):
        shortcuts, typed = [], []
        with mock.patch.object(app, "send_native_shortcut", side_effect=lambda s: shortcuts.append(s.vk) or True), \
                mock.patch.object(app, "send_native_unicode_text", side_effect=lambda t: typed.append(t) or True), \
                mock.patch.object(app, "send_native_keyboard_text", side_effect=lambda t: typed.append(t) or True):
            result = app.fill_and_confirm_native_nest_dialog(name, type_name=type_name)
        return result, shortcuts, typed

    def test_the_name_is_not_typed_when_the_plugin_will_name_the_nest(self):
        result, shortcuts, typed = self._run(type_name=False)
        self.assertTrue(result)
        self.assertEqual(typed, [])
        self.assertEqual(shortcuts, [ENTER])

    def test_the_name_is_typed_when_there_is_no_plugin_to_do_it(self):
        result, shortcuts, typed = self._run(type_name=True)
        self.assertTrue(result)
        self.assertEqual(typed, ["VFX Shot - TRALALA"])
        self.assertEqual(shortcuts[-1], ENTER)

    def test_typing_is_the_default_so_existing_callers_keep_working(self):
        _result, _shortcuts, typed = self._run(type_name=True)
        self.assertEqual(len(typed), 1)


class CapsLockWhileTypingTests(unittest.TestCase):
    def test_caps_lock_is_turned_off_for_the_typing_and_back_on_after(self):
        events = []
        with mock.patch.object(app, "caps_lock_is_on", return_value=True), \
                mock.patch.object(app, "toggle_caps_lock", side_effect=lambda: events.append("toggle")), \
                mock.patch.object(app, "send_native_shortcut", return_value=True), \
                mock.patch.object(app, "send_native_unicode_text", side_effect=lambda t: events.append("type") or True), \
                mock.patch.object(app.time, "sleep"):
            app.fill_and_confirm_native_nest_dialog("Name", type_name=True)
        self.assertEqual(events, ["toggle", "type", "toggle"])

    def test_caps_lock_is_left_alone_when_it_is_off(self):
        events = []
        with mock.patch.object(app, "caps_lock_is_on", return_value=False), \
                mock.patch.object(app, "toggle_caps_lock", side_effect=lambda: events.append("toggle")), \
                mock.patch.object(app, "send_native_shortcut", return_value=True), \
                mock.patch.object(app, "send_native_unicode_text", return_value=True):
            app.fill_and_confirm_native_nest_dialog("Name", type_name=True)
        self.assertEqual(events, [])

    def test_caps_lock_is_restored_even_if_the_typing_fails(self):
        events = []
        with mock.patch.object(app, "caps_lock_is_on", return_value=True), \
                mock.patch.object(app, "toggle_caps_lock", side_effect=lambda: events.append("toggle")), \
                mock.patch.object(app, "send_native_shortcut", return_value=True), \
                mock.patch.object(app, "send_native_unicode_text", side_effect=RuntimeError("boom")), \
                mock.patch.object(app.time, "sleep"):
            with self.assertRaises(RuntimeError):
                app.fill_and_confirm_native_nest_dialog("Name", type_name=True)
        self.assertEqual(events, ["toggle", "toggle"])


class _SnapshotAdapter(StubAdapter):
    def __init__(self, guids):
        super().__init__()
        self._guids = guids

    def snapshot_sequence_guids(self, timeout_ms=1500):
        return self._guids

    def next_nest_codename(self, timeout_ms=1200):
        return "FXN-001"

    def organize_native_nest(self, *args, **kwargs):
        return {"found": True}


class NestFlowTests(unittest.TestCase):
    """_execute_timeline_action decides whether the dialog is typed into."""

    @classmethod
    def setUpClass(cls):
        cls._real_factory = app.create_execution_adapter
        cls.adapter = _SnapshotAdapter(["g-1"])
        app.create_execution_adapter = lambda *a, **k: cls.adapter
        cls.palette = app.QtEffectPalette()

    @classmethod
    def tearDownClass(cls):
        cls.palette.shutdown()
        app.create_execution_adapter = cls._real_factory

    def _confirm_args(self, guids):
        self.adapter._guids = guids
        self.palette.window_controller.previous_handle = 1234
        seen = {}
        shortcut = app.PremiereCommandShortcut(vk=0x4E, ctrl=True)
        with mock.patch.object(app, "find_premiere_command_shortcut", return_value=(shortcut, None)), \
                mock.patch.object(app, "activate_window_handle_native"), \
                mock.patch.object(app, "send_native_shortcut", return_value=True), \
                mock.patch.object(app, "dispatch_when_window_foreground", side_effect=lambda p, h, dispatch, action: dispatch()), \
                mock.patch.object(app, "schedule_native_nest_dialog_confirmation",
                                  side_effect=lambda palette, hwnd, name, **kw: seen.update(name=name, **kw)):
            handled = self.palette._execute_timeline_action(
                {"action": "nest", "nestMode": "premiere", "nestName": "VFX Shot", "nestBin": "Nested Clips"})
            end = time.time() + 0.6
            while time.time() < end and not seen:
                self.palette.app.processEvents()
                time.sleep(0.005)
        self.assertTrue(handled)
        return seen

    def test_with_the_plugin_reachable_the_dialog_is_only_confirmed(self):
        seen = self._confirm_args(["g-1"])
        self.assertIs(seen["type_name"], False)

    def test_without_the_plugin_the_name_is_typed_as_before(self):
        seen = self._confirm_args(None)
        self.assertIs(seen["type_name"], True)


if __name__ == "__main__":
    unittest.main()
