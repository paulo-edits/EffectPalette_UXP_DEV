"""The app window's section view-models, headless, against a fake services object."""

from __future__ import annotations

import unittest

from settings_view_models import GeneralSettingsViewModel


class FakeSettingsServices:
    def __init__(self):
        self.language = "en"
        self.prefs = {"animations": True, "reconstructEasing": True}
        self.startup = False
        self.startup_allowed = True
        self.calls = []

    def current_language(self):
        return self.language

    def set_language(self, code):
        self.calls.append(("set_language", code))
        self.language = code

    def load_preferences(self):
        return dict(self.prefs)

    def save_preferences(self, *, animations, reconstruct_easing):
        self.calls.append(("save_preferences", animations, reconstruct_easing))
        self.prefs = {"animations": animations, "reconstructEasing": reconstruct_easing}

    def startup_enabled(self):
        return self.startup

    def set_startup_enabled(self, enabled):
        self.calls.append(("set_startup_enabled", enabled))
        if not self.startup_allowed:
            return False
        self.startup = enabled
        return True

    def translate(self, key, **kwargs):
        return key


class GeneralSettingsViewModelTests(unittest.TestCase):
    def setUp(self):
        self.services = FakeSettingsServices()
        self.vm = GeneralSettingsViewModel(self.services)

    def test_reads_the_current_settings(self):
        self.assertEqual(self.vm.language, "en")
        self.assertEqual(self.vm.languageIndex, 0)
        self.assertEqual([entry["code"] for entry in self.vm.languages], ["en", "pt"])
        self.assertTrue(self.vm.animations)
        self.assertTrue(self.vm.reconstructEasing)
        self.assertFalse(self.vm.startWithWindows)
        self.assertEqual(self.vm.startupError, "")

    def test_animations_apply_and_save_immediately(self):
        seen = []
        self.vm.animationsChanged.connect(lambda: seen.append(self.vm.animations))
        self.vm.set_animations(False)
        self.assertEqual(self.services.calls, [("save_preferences", False, True)])
        self.assertEqual(seen, [False])
        self.vm.set_animations(False)  # no change, no second save
        self.assertEqual(len(self.services.calls), 1)

    def test_reconstruct_easing_saves_with_the_current_animations(self):
        self.vm.set_reconstruct_easing(False)
        self.assertEqual(self.services.calls, [("save_preferences", True, False)])
        self.assertFalse(self.vm.reconstructEasing)

    def test_language_switches_through_the_services(self):
        self.vm.set_language("pt")
        self.assertEqual(self.services.calls, [("set_language", "pt")])
        self.assertEqual(self.vm.language, "pt")
        self.assertEqual(self.vm.languageIndex, 1)

    def test_unknown_or_unchanged_language_is_ignored(self):
        self.vm.set_language("xx")
        self.vm.set_language("en")
        self.assertEqual(self.services.calls, [])

    def test_start_with_windows_when_windows_allows_it(self):
        self.vm.set_start_with_windows(True)
        self.assertTrue(self.vm.startWithWindows)
        self.assertEqual(self.vm.startupError, "")

    def test_start_with_windows_refused_keeps_the_old_state_and_says_so(self):
        self.services.startup_allowed = False
        self.vm.set_start_with_windows(True)
        self.assertFalse(self.vm.startWithWindows)
        self.assertEqual(self.vm.startupError, "settings_startup_failed")
        self.services.startup_allowed = True
        self.vm.set_start_with_windows(True)
        self.assertTrue(self.vm.startWithWindows)
        self.assertEqual(self.vm.startupError, "")

    def test_refresh_picks_up_changes_made_elsewhere(self):
        seen = []
        self.vm.languageChanged.connect(lambda: seen.append(self.vm.language))
        self.services.language = "pt"   # e.g. switched from the tray
        self.vm.refresh()
        self.assertEqual(seen, ["pt"])
        self.assertEqual(self.vm.languageIndex, 1)


if __name__ == "__main__":
    unittest.main()
