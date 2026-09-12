"""The app window's QML, loaded into the palette's engine, offscreen. Proves bindings and
structure, nothing about Premiere or about how the native frame behaves."""

from __future__ import annotations

import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets

from palette_view_models import ApplyController, PaletteViewModel
from qml_host import QmlPaletteHost
from test_view_models import CATALOG, FakeAdapter, FakeQueryServices, FakeScheduler


def qt_app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class AppWindowShellTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        services = FakeQueryServices(CATALOG)
        self.host = QmlPaletteHost(PaletteViewModel(services), ApplyController(FakeAdapter(), FakeScheduler()),
                                   services.translate, animations_enabled=False)
        self.host.load()
        self.window = self.host.load_app_window(self.context())
        from shortcut_keys import install_shortcut_capture
        install_shortcut_capture(self.window, self.shortcuts)
        self.window.show()
        self._settle()

    def context(self):
        from settings_view_models import GeneralSettingsViewModel, ShortcutsViewModel
        from test_settings_view_models import FakeSettingsServices
        self.services = FakeSettingsServices()
        self.general = GeneralSettingsViewModel(self.services)
        self.shortcuts = ShortcutsViewModel(self.services)
        return {"general": self.general, "shortcuts": self.shortcuts}

    def tearDown(self):
        self.host.shutdown()

    def _settle(self, seconds=0.2):
        end = time.time() + seconds
        while time.time() < end:
            self.app.processEvents()
            time.sleep(0.005)

    def _find(self, name):
        def walk(item):
            for child in item.childItems():
                if child.objectName() == name:
                    return child
                found = walk(child)
                if found is not None:
                    return found
            return None
        return walk(self.window.contentItem())

    def _find_in(self, parent, name):
        for child in parent.childItems():
            if child.objectName() == name:
                return child
            found = self._find_in(child, name)
            if found is not None:
                return found
        return None

    def _click(self, name):
        from PySide6 import QtTest
        item = self._find(name)
        center = item.mapToScene(QtCore.QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QtTest.QTest.mouseClick(self.window, QtCore.Qt.MouseButton.LeftButton,
                                QtCore.Qt.KeyboardModifier.NoModifier, center)
        self._settle(0.05)

    def test_loads_without_warnings_next_to_the_palette(self):
        self.assertEqual(self.host.warnings, [])
        self.assertIsNot(self.window, self.host.window)
        self.assertEqual(self.window.objectName(), "appWindow")

    def test_is_a_normal_window_not_a_tool_or_always_on_top(self):
        flags = self.window.flags()
        self.assertFalse(flags & QtCore.Qt.WindowType.Tool == QtCore.Qt.WindowType.Tool)
        self.assertFalse(flags & QtCore.Qt.WindowType.WindowStaysOnTopHint)

    def test_publishes_the_title_bar_geometry_for_the_native_chrome(self):
        self.assertEqual(self.window.property("chromeTitleHeight"), 40)
        self.assertEqual(self.window.property("chromeButtonWidth"), 46)
        self.assertEqual(self._find("titleBar").height(), 40)

    def test_rail_has_one_item_per_section(self):
        for name in ("general", "shortcuts", "aliases", "diagnostics"):
            self.assertIsNotNone(self._find(f"rail_{name}"), name)

    def test_show_section_switches_the_visible_page(self):
        self.assertEqual(self.window.property("section"), "general")
        self.window.showSection("aliases")
        self._settle(0.05)
        self.assertEqual(self.window.property("section"), "aliases")
        self.assertTrue(self._find("page_aliases").isVisible())
        self.assertFalse(self._find("page_general").isVisible())

    def test_unknown_section_is_ignored(self):
        self.window.showSection("nope")
        self.assertEqual(self.window.property("section"), "general")

    def test_closing_only_hides_it(self):
        self.window.close()
        self._settle(0.05)
        self.assertFalse(self.window.isVisible())
        self.assertIn(self.window, self.host.engine.rootObjects())


class GeneralSectionTests(AppWindowShellTests):
    """The shell tests rerun, plus the General section's own."""

    def test_switches_mirror_the_view_model(self):
        self.assertTrue(self._find("animationsSwitch").property("checked"))
        self.assertFalse(self._find("startupSwitch").property("checked"))

    def test_clicking_a_switch_applies_immediately(self):
        self._click("animationsSwitch")
        self.assertEqual(self.services.calls, [("save_preferences", False, True)])
        self.assertFalse(self._find("animationsSwitch").property("checked"))

    def test_a_refused_change_shows_inline_and_the_switch_stays(self):
        self.services.startup_allowed = False
        self._click("startupSwitch")
        self.assertFalse(self._find("startupSwitch").property("checked"))
        error = self._find_in(self._find("startupRow"), "rowError")
        self.assertTrue(error.isVisible())
        self.assertEqual(error.property("text"), "settings_startup_failed")

    def test_language_select_follows_the_view_model(self):
        select = self._find("languageSelect")
        self.assertEqual(select.property("currentIndex"), 0)
        self.services.language = "pt"
        self.general.refresh()
        self._settle(0.05)
        self.assertEqual(select.property("currentIndex"), 1)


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
