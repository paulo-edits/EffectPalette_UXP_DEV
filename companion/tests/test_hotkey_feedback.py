"""A custom shortcut applies something with the palette closed, so nobody is looking at it.

Before, the shortcut fired the action and dropped the result: "select a clip first" never
surfaced, and an insertion skipped the free-track pre-check the palette does. These drive the
real QtEffectPalette offscreen with a scripted adapter and a fake tray.
"""

from __future__ import annotations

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


class ScriptedAdapter(StubAdapter):
    """Answers every request with one scripted status, and records what was asked."""

    def __init__(self, status="done", error_message=None):
        super().__init__()
        self.status = status
        self.error_message = error_message
        self.executed = []
        self.track_checks = []
        self.data = {}

    def execute(self, effect):
        self.executed.append(effect)
        return 1000.0 + len(self.executed)

    def check_track_availability(self, generic_key="", tree_path="", favorite_name=""):
        self.track_checks.append(generic_key)
        return 5000.0 + len(self.track_checks)

    def poll_status(self, timestamp):
        if timestamp is not None and timestamp >= 5000.0:
            return "done"  # the track pre-check: a free track exists
        return self.status

    def last_response_data(self, timestamp):
        if timestamp is not None and timestamp >= 5000.0:
            return {"needsVideo": True, "videoAvailable": True, "needsAudio": False}
        return self.data

    def last_error_message(self, timestamp):
        return self.error_message


class FakeTray:
    def __init__(self):
        self.messages = []

    def notify(self, message):
        self.messages.append(message)


class HotkeyFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._real_factory = app.create_execution_adapter
        cls.adapter = ScriptedAdapter()
        app.create_execution_adapter = lambda *a, **k: cls.adapter
        cls.palette = app.QtEffectPalette()

    @classmethod
    def tearDownClass(cls):
        cls.palette.shutdown()
        app.create_execution_adapter = cls._real_factory

    def setUp(self):
        self.tray = FakeTray()
        self.palette.tray = self.tray
        self.adapter.status = "done"
        self.adapter.error_message = None
        self.adapter.executed.clear()
        self.adapter.track_checks.clear()
        self.adapter.data = {}
        self.palette.apply_controller.reset()
        if self.palette.is_open:
            self.palette.hide()
        self._settle(0.2)

    def _settle(self, seconds=0.6):
        end = time.time() + seconds
        while time.time() < end:
            self.palette.app.processEvents()
            time.sleep(0.005)

    def _run(self, effect, **action):
        action = {"type": "apply_search", "query": "anything", **action}
        with mock.patch.object(app, "resolve_action_query_items", return_value=[effect]):
            handled = app.execute_configured_hotkey_action(self.palette, action)
        self._settle()
        return handled

    def test_a_failed_apply_with_the_palette_closed_is_announced(self):
        self.adapter.status = "error_execution_failed"
        self.adapter.error_message = "Select at least one video clip in the Timeline."
        self._run({"name": "Gaussian Blur", "type": "video"})
        self.assertEqual(len(self.tray.messages), 1)
        self.assertIn("Select at least one video clip", self.tray.messages[0])
        self.assertIn("Gaussian Blur", self.tray.messages[0])

    def test_a_timeout_with_the_palette_closed_is_announced(self):
        self.adapter.status = None  # the adapter never answers
        with mock.patch.object(app, "apply_status_timeout_ms", return_value=100.0):
            self._run({"name": "Gaussian Blur", "type": "video"})
            self._settle(0.4)
        self.assertEqual(len(self.tray.messages), 1)

    def test_a_successful_apply_stays_silent(self):
        self._run({"name": "Gaussian Blur", "type": "video"})
        self.assertEqual(self.adapter.executed[0]["name"], "Gaussian Blur")
        self.assertEqual(self.tray.messages, [])

    def test_a_preset_that_left_settings_out_is_announced(self):
        self.adapter.data = {"skippedParameters": [{"name": "Blob", "effect": "Lumetri Color"}]}
        self._run({"name": "Zoom Out", "type": "preset", "category": "Presets"})
        self.assertEqual(len(self.tray.messages), 1)
        self.assertIn("Blob", self.tray.messages[0])

    # --- a preset that could not set every parameter (the palette is open: it was used) -------

    LUMETRI_SKIPPED = [{"name": "Blob" if i == 0 else None, "index": i, "effect": "Lumetri Color"} for i in range(24)]

    def _apply_with_the_palette_open(self, skipped):
        self.palette.show()
        self._settle(0.2)
        self.adapter.data = {"skippedParameters": skipped}
        self.palette.apply_controller.begin({"name": "Zoom Out", "type": "preset"})
        self.palette._dispatch_apply({"name": "Zoom Out", "type": "preset", "category": "Presets"})

    def test_a_partial_preset_closes_the_palette_as_fast_as_any_other_apply(self):
        # It used to hold the palette open for four seconds, keys going to its search field,
        # just so the list of what was left out could be read.
        self._apply_with_the_palette_open(self.LUMETRI_SKIPPED)
        self._settle(0.9)
        self.assertFalse(self.palette.is_open)

    def test_what_was_left_out_reaches_the_user_through_the_tray_after_it_closes(self):
        self._apply_with_the_palette_open(self.LUMETRI_SKIPPED)
        self._settle(0.9)
        self.assertEqual(len(self.tray.messages), 1)
        self.assertIn("Zoom Out", self.tray.messages[0])
        self.assertIn("Lumetri Color", self.tray.messages[0])

    def test_a_preset_cut_at_the_end_of_a_short_clip_says_so(self):
        self.palette.apply_controller.begin({"name": "x", "type": "preset"})
        self.palette.apply_controller.set_command_timestamp(1.0)
        self.adapter.data = {"animationCutAtClipEnd": True}
        self.assertTrue(self.palette._animation_cut_at_clip_end())
        self.adapter.data = {"animationCutAtClipEnd": False}
        self.assertFalse(self.palette._animation_cut_at_clip_end())

    def test_the_list_is_grouped_by_effect_not_one_unnamed_number_per_parameter(self):
        self.palette.apply_controller.begin({"name": "x", "type": "preset"})
        self.palette.apply_controller.set_command_timestamp(1.0)
        self.adapter.data = {"skippedParameters": self.LUMETRI_SKIPPED}
        text = self.palette._skipped_preset_parameters()
        self.assertEqual(text, "Lumetri Color (24)")

    def test_a_few_named_parameters_are_still_named(self):
        self.palette.apply_controller.begin({"name": "x", "type": "preset"})
        self.palette.apply_controller.set_command_timestamp(1.0)
        self.adapter.data = {"skippedParameters": [
            {"name": "Curve Graph", "index": 3, "effect": "Impact Wiggle"},
            {"name": "Curve Graph", "index": 3, "effect": "Impact Wiggle"},
            {"name": None, "index": 7, "effect": "Sapphire Glow"},
        ]}
        self.assertEqual(self.palette._skipped_preset_parameters(), "Curve Graph (Impact Wiggle), Sapphire Glow (1)")

    def test_no_tray_message_while_the_palette_is_open(self):
        # The status strip already says it; a second notice would just be noise.
        self.palette.show()
        self._settle(0.2)
        self.adapter.status = "error_execution_failed"
        self.adapter.error_message = "Select at least one video clip in the Timeline."
        self._run({"name": "Gaussian Blur", "type": "video"})
        self.assertEqual(self.tray.messages, [])

    def test_an_insertion_checks_for_a_free_track_first(self):
        self._run({"name": "Adjustment Layer", "type": "generic_item", "genericKey": "adjustment_layer"})
        self.assertEqual(self.adapter.track_checks, ["adjustment_layer"])
        self.assertEqual(len(self.adapter.executed), 1)

    def test_a_second_shortcut_during_an_apply_is_ignored(self):
        self.adapter.status = None  # still in flight
        self._run({"name": "Gaussian Blur", "type": "video"})
        self.assertTrue(self.palette.apply_controller.busy)
        handled = self._run({"name": "Ultra Key", "type": "video"})
        self.assertFalse(handled)
        self.assertEqual([e["name"] for e in self.adapter.executed], ["Gaussian Blur"])

    def test_missing_label_shortcut_with_palette_closed_is_announced(self):
        with mock.patch.object(app, "find_premiere_command_shortcut", return_value=(None, None)):
            handled = app.execute_configured_hotkey_action(self.palette, {"type": "label", "labelIndex": 0})
        self.assertTrue(handled)
        self.assertEqual(self.tray.messages, [app.tr("status_label_shortcut_unavailable")])


if __name__ == "__main__":
    unittest.main()
