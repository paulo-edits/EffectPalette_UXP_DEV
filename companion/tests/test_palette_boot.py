"""Boots the real QtEffectPalette offscreen and drives it end to end.

The other suites test the view-models and the QML in isolation, which means a method
deleted during the QML rewrite but still *called* from __init__ or a loader callback
slips through all of them. This suite constructs the real thing and exercises the paths
those callbacks take.

The execution adapter is stubbed so this never talks to a running Premiere.
"""

from __future__ import annotations

import os
import sys
import time
import unittest
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _test_env import ensure_isolated_test_env

ensure_isolated_test_env()

import app


class StubAdapter:
    backend_name = "stub"

    def __init__(self):
        self.sent = []
        self.live_refreshes = 0

    def refresh_live_catalogs(self):
        self.live_refreshes += 1
        return True

    def is_success(self, status):
        return status == "done"

    def is_terminal(self, status):
        return status == "done" or bool(status and str(status).startswith("error"))

    def poll_status(self, timestamp):
        return None

    def diagnostics(self):
        return {"backend": self.backend_name}

    def stop(self):
        pass


class PaletteBootTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Never reach for the real port; a live plugin would otherwise connect here.
        cls._real_factory = app.create_execution_adapter
        app.create_execution_adapter = lambda *a, **k: StubAdapter()
        cls.palette = app.QtEffectPalette()

    @classmethod
    def tearDownClass(cls):
        cls.palette.shutdown()
        app.create_execution_adapter = cls._real_factory

    def _settle(self, seconds=0.4):
        end = time.time() + seconds
        while time.time() < end:
            self.palette.app.processEvents()
            time.sleep(0.005)

    def test_it_builds_a_quick_window(self):
        self.assertIsNotNone(self.palette.window)
        self.assertIsNotNone(self.palette.qml_host)
        self.assertEqual(self.palette.qml_host.warnings, [])

    def test_the_window_controller_is_wired(self):
        self.assertIsNotNone(self.palette.window_controller)
        self.assertIsInstance(self.palette._window_hwnd(), int)

    def test_loader_snapshot_callback_does_not_raise(self):
        # This is the callback that kept a reference to a deleted widget method.
        self.palette._on_loader_snapshot_ready(self.palette.loader.snapshot)
        self._settle(0.1)

    def test_open_search_and_close(self):
        self.palette.show()
        self._settle()
        self.assertTrue(self.palette.is_open)
        self.assertTrue(self.palette.window.property("shellVisible"))

        self.palette.window.setProperty("searchText", "blur")
        self._settle()
        self.assertGreater(self.palette.view_model.results.rowCount(), 0)
        self.assertTrue(self.palette.view_model.statusText)

        self.palette.hide()
        self._settle()
        self.assertFalse(self.palette.is_open)
        self.assertFalse(self.palette.window.property("shellVisible"))

    @unittest.skipUnless(hasattr(__import__("ctypes"), "WinDLL"), "Windows only")
    def test_show_does_not_ask_dwm_for_a_native_frame(self):
        # A DWM frame (rounded corners, border, shadow) spans the whole native window and
        # appears at once, while the QML content fades in: an empty box on every open.
        import ctypes
        from unittest import mock

        loaded = []
        real_windll = ctypes.WinDLL

        def spy(name, *args, **kwargs):
            loaded.append(str(name).lower())
            return real_windll(name, *args, **kwargs)

        with mock.patch.object(ctypes, "WinDLL", side_effect=spy):
            self.palette.show()
            self._settle(0.2)
            self.palette.hide()
            self._settle()
        self.assertNotIn("dwmapi", loaded)

    def test_margin_pass_through_runs_only_while_open_and_focused(self):
        self.palette.show()
        self._settle(0.1)
        self.palette._report_focus_acquired(0)
        self.assertTrue(self.palette.margin_pass_through.running)
        self.palette.hide()
        self._settle()
        self.assertFalse(self.palette.margin_pass_through.running)

    def _find_item(self, name):
        def walk(item):
            for child in item.childItems():
                if child.objectName() == name:
                    return child
                found = walk(child)
                if found is not None:
                    return found
            return None
        return walk(self.palette.window.contentItem())

    def test_language_switch_retranslates_the_open_palette(self):
        # apply_language switches in memory only; it must never write settings.json.
        from unittest import mock
        original = app.CURRENT_LANGUAGE
        other = "pt" if original != "pt" else "en"
        with mock.patch.object(app, "_save_language") as save:
            try:
                app.apply_language(other)
                self.palette.on_language_changed()
                self._settle(0.2)
                self.assertEqual(self._find_item("searchPlaceholder").property("text"),
                                 app.tr("search_placeholder"))
                self.assertEqual(app.CURRENT_LANGUAGE, other)
            finally:
                app.apply_language(original)
                self.palette.on_language_changed()
                self._settle(0.2)
            save.assert_not_called()

    def test_app_window_opens_on_the_requested_section(self):
        self.palette.show_app_window("shortcuts")
        self._settle(0.2)
        window = self.palette.app_window
        self.assertIsNotNone(window)
        self.assertTrue(window.isVisible())
        self.assertEqual(window.property("section"), "shortcuts")
        # A second call reuses the same window.
        self.palette.show_app_window("general")
        self._settle(0.1)
        self.assertIs(self.palette.app_window, window)
        self.assertEqual(window.property("section"), "general")
        window.close()
        self._settle(0.1)
        self.assertFalse(window.isVisible())

    def test_general_animations_switch_reaches_the_palette_live(self):
        from unittest import mock
        with mock.patch.object(app, "save_app_preferences") as save:  # never the real settings file
            original = self.palette.animations_enabled
            try:
                self.palette.general_settings.set_animations(not original)
                self._settle(0.05)
                save.assert_called_once()
                self.assertEqual(self.palette.animations_enabled, not original)
                theme = self.palette.window.property("themeProbe")
                self.assertEqual(theme.property("animationsEnabled"), not original)
            finally:
                self.palette.general_settings.set_animations(original)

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

    def test_aliases_section_saves_valid_rows_only(self):
        from unittest import mock
        self.palette.show_app_window("aliases")
        self._settle(0.1)
        aliases = self.palette.aliases_settings
        before = len(aliases.model.rows())
        row_id = None
        try:
            with mock.patch.object(app, "save_alias_entries") as save:   # never the real settings file
                row_id = aliases.add_alias()
                aliases.set_alias(row_id, "zz-boot-test")   # no target: an error, so not saved
                aliases.flush()
                save.assert_not_called()
                self.assertEqual(aliases.model.rows()[-1]["rowState"], "error")
        finally:
            if row_id is not None:
                aliases.remove(row_id)
                with mock.patch.object(app, "save_alias_entries"):
                    aliases.flush()
            self.assertEqual(len(aliases.model.rows()), before)
            self.palette.app_window.hide()

    def test_diagnostics_section_lists_the_checks(self):
        self.palette.show_app_window("diagnostics")
        self._settle(0.1)
        keys = [row["key"] for row in self.palette.diagnostics_settings.model.rows()]
        self.assertEqual(keys, ["premiere", "catalog", "uxp_transport", "shortcut_profile", "premiere_bindings",
                                "global_shortcuts", "executor", "preset_catalog"])
        self.palette.app_window.hide()

    def test_confirming_the_nest_panel_takes_the_resolved_route(self):
        from unittest import mock
        effect = next(item for item in app.TIMELINE_ACTIONS if item.get("action") == "nest")

        # Native: Premiere's own Nest keystroke, as the widget palette routed it.
        self.palette._pending_nest_effect = dict(effect)
        with mock.patch.object(app, "resolve_nest_mode", return_value="premiere"), \
             mock.patch.object(self.palette, "_execute_timeline_action", return_value=True) as native, \
             mock.patch.object(app, "execute_effect_through_adapter") as api:
            self.palette._confirm_nest_options("Interview")
        native.assert_called_once()
        sent = native.call_args.args[0]
        self.assertEqual((sent["nestMode"], sent["nestName"], sent["nestBin"]),
                         ("premiere", "Interview", app.DEFAULT_NEST_BIN))
        api.assert_not_called()

        # API: through the normal apply, so the palette is busy and polls for the result.
        self.palette._pending_nest_effect = dict(effect)
        with mock.patch.object(app, "resolve_nest_mode", return_value="api"), \
             mock.patch.object(app, "execute_effect_through_adapter", return_value=123.0) as api:
            try:
                self.palette._confirm_nest_options("")
                self.assertTrue(self.palette.apply_controller.busy)
                self.assertEqual(api.call_args.args[1]["nestMode"], "api")
                self.assertEqual(api.call_args.args[1]["nestBin"], app.DEFAULT_NEST_BIN)
            finally:
                if self.palette._apply_poll_job is not None:
                    self.palette.root.after_cancel(self.palette._apply_poll_job)
                    self.palette._apply_poll_job = None
                self.palette.apply_controller.reset()

    def test_a_partially_applied_preset_says_what_was_left_out(self):
        from unittest import mock
        adapter = self.palette.execution_adapter
        data = {"skippedParameters": [{"effect": "Impact Wiggle", "matchName": "AE.Impact_Wiggle_FX",
                                       "index": 17, "name": "Curve Graph"}]}
        self.palette.apply_controller.begin({"name": "Soft Wiggle 01", "type": "preset"}, 42.0)
        try:
            with mock.patch.object(adapter, "last_response_data", return_value=data, create=True), \
                 mock.patch.object(adapter, "is_success", return_value=True, create=True):
                self.palette._complete_apply("done")
            status = self.palette.view_model.statusText
            self.assertIn("Soft Wiggle 01", status)
            self.assertIn("Curve Graph (Impact Wiggle)", status)
            self.assertEqual(self.palette.apply_controller.state, "success")
        finally:
            if self.palette._apply_close_job is not None:
                self.palette.root.after_cancel(self.palette._apply_close_job)
                self.palette._apply_close_job = None
            self.palette.apply_controller.reset()

    def test_selection_moves(self):
        self.palette.window.setProperty("searchText", "blur")
        self._settle()
        self.palette._move_selection(1)
        self.assertEqual(self.palette.view_model.selectedIndex, 1)
        self.assertIsNotNone(self.palette._selected_payload())

    def test_nest_panel_round_trip(self):
        self.palette._show_nest_options({"name": "Nest", "type": "timeline_action"})
        self._settle(0.2)
        self.assertTrue(self.palette.window.property("nestPanelOpen"))
        self.palette._close_nest_options(restore=False)
        self._settle(0.2)
        self.assertFalse(self.palette.window.property("nestPanelOpen"))

    def test_apply_lifecycle_drives_the_status(self):
        self.palette.apply_controller.begin({"name": "Gaussian Blur", "type": "effect_video"})
        self._settle(0.1)
        self.assertTrue(self.palette.apply_controller.busy)
        self.palette._complete_apply("error:NO_SELECTION")
        self._settle(0.1)
        self.assertEqual(self.palette.apply_controller.state, "error")
        self.assertTrue(self.palette.view_model.statusText)

    def test_opening_the_palette_asks_for_a_fresh_read_of_the_project(self):
        # The background poll is slow now; opening the palette is what keeps project items fresh.
        before = self.palette.execution_adapter.live_refreshes
        self.palette.show()
        self._settle(0.1)
        self.assertEqual(self.palette.execution_adapter.live_refreshes, before + 1)
        self.palette.hide()
        self._settle()

    def test_a_burst_of_file_events_from_the_watcher_thread_refreshes_once(self):
        # watchdog calls schedule_data_refresh on its own thread. It used to cancel the pending
        # timer from there: Qt refuses to stop a timer from another thread ("killTimer: Timers
        # cannot be stopped from another thread"), so the cancel did nothing and every event of
        # a burst of catalog writes triggered its own reload.
        import threading
        from unittest import mock
        from PySide6 import QtCore

        messages = []
        previous = QtCore.qInstallMessageHandler(lambda mode, ctx, msg: messages.append(msg))
        try:
            with mock.patch.object(self.palette.loader, "request_refresh") as refresh:
                def watcher():
                    for _ in range(5):
                        self.palette.schedule_data_refresh()
                        time.sleep(0.005)

                thread = threading.Thread(target=watcher)
                thread.start()
                while thread.is_alive():  # the UI thread keeps running while the watcher fires
                    self.palette.app.processEvents()
                    time.sleep(0.001)
                self._settle(0.6)
            self.assertEqual(refresh.call_count, 1, "one burst, one reload")
        finally:
            QtCore.qInstallMessageHandler(previous)
        self.assertEqual([m for m in messages if "killTimer" in m or "another thread" in m], [])

    def test_manual_refresh_does_not_raise(self):
        self.palette._manual_refresh()
        self._settle(0.1)

    def test_open_search_shortcut_fills_the_query(self):
        # The "Open FX.palette" command every user can bind, and any alias-style open_search action.
        raised = []
        original_hook = sys.excepthook
        sys.excepthook = lambda t, v, tb: raised.append(f"{t.__name__}: {v}")
        try:
            app.execute_configured_hotkey_action(self.palette, {"type": "open_search", "query": "blur"})
            self._settle()
        finally:
            sys.excepthook = original_hook
        self.assertEqual(raised, [])
        self.assertTrue(self.palette.is_open)
        self.assertEqual(self.palette.window.property("searchText"), "blur")
        self.assertGreater(self.palette.view_model.results.rowCount(), 0)
        self.palette.hide()
        self._settle()

    def test_the_palette_can_be_dismissed_while_an_apply_is_in_flight(self):
        # A stuck apply (up to 45 s for a generic item) must not pin the palette over Premiere.
        self.palette.show()
        self._settle()
        self.palette.apply_controller.begin({"name": "Bars and Tone", "type": "generic_item"})
        try:
            self.palette.hide()
            self._settle()
            self.assertFalse(self.palette.is_open)
            self.assertTrue(self.palette.apply_controller.busy, "hiding must not cancel the apply itself")
        finally:
            self.palette.apply_controller.reset()

    def test_a_failed_apply_shows_the_plugins_own_message(self):
        from unittest import mock
        adapter = self.palette.execution_adapter
        message = "Select at least one video clip in the Timeline."
        self.palette.apply_controller.begin({"name": "Gaussian Blur", "type": "video"}, 43.0)
        try:
            with mock.patch.object(adapter, "last_error_message", return_value=message, create=True):
                self.palette._complete_apply("error_execution_failed")
            self.assertEqual(self.palette.apply_controller.state, "error")
            self.assertIn(message, self.palette.view_model.statusText)
        finally:
            self.palette.apply_controller.reset()


if __name__ == "__main__":
    unittest.main()
