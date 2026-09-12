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
        self.window.show()
        self._settle()

    def context(self):
        from settings_view_models import GeneralSettingsViewModel
        from test_settings_view_models import FakeSettingsServices
        self.services = FakeSettingsServices()
        self.general = GeneralSettingsViewModel(self.services)
        return {"general": self.general}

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
