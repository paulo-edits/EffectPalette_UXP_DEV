"""Unit tests for Phase A: frecency ranking, pins, idle state, multi-token search, and slash hints."""

from __future__ import annotations

import dataclasses
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import app
import frecency
from palette_view_models import PaletteViewModel, ResultsModel


class FrecencyHelpersTests(unittest.TestCase):
    def test_item_key_distinguishes_presets_by_category_and_ignores_slash_commands(self):
        self.assertEqual(
            frecency.item_key({"type": "video", "name": "Gaussian Blur"}),
            "video:Gaussian Blur",
        )
        self.assertEqual(
            frecency.item_key({"type": "preset", "category": "Zooms", "name": "Pop In"}),
            "preset:Zooms:Pop In",
        )
        self.assertEqual(
            frecency.item_key({"type": "slash_command", "name": "/v"}),
            "",
        )

    def test_frecency_decays_over_time_and_stays_below_tier_gap(self):
        now = 1_700_000_000.0
        fresh = frecency.frecency_score(10, now, now_ts=now)
        two_weeks_old = frecency.frecency_score(10, now - 14 * 86400, now_ts=now)
        self.assertAlmostEqual(two_weeks_old, fresh / 2.0, places=4)

        huge_usage = {"video:Gaussian Blur": {"count": 10_000, "lastUsed": now}}
        bonus = frecency.frecency_bonus("video:Gaussian Blur", huge_usage, now_ts=now)
        self.assertGreater(bonus, 40.0)
        self.assertLess(bonus, frecency.FRECENCY_MAX_BONUS)

    def test_record_usage_and_toggle_pin(self):
        item = {"type": "video", "name": "Transform"}
        usage = frecency.record_usage_in_dict({}, item, now_ts=1000.0)
        usage = frecency.record_usage_in_dict(usage, item, now_ts=2000.0)
        self.assertEqual(usage["video:Transform"], {"count": 2, "lastUsed": 2000.0})

        pins, pinned = frecency.toggle_pin_in_list([], item)
        self.assertTrue(pinned)
        self.assertEqual(pins, ["video:Transform"])
        pins, pinned = frecency.toggle_pin_in_list(pins, item)
        self.assertFalse(pinned)
        self.assertEqual(pins, [])

    def test_build_idle_items_puts_pins_first_then_top_frequent(self):
        now = 1_700_000_000.0
        catalog = [
            {"type": "video", "name": "Gaussian Blur"},
            {"type": "video", "name": "Transform"},
            {"type": "audio", "name": "Parametric EQ"},
            {"type": "video", "name": "Lumetri Color"},
        ]
        usage = {
            "video:Lumetri Color": {"count": 12, "lastUsed": now},
            "audio:Parametric EQ": {"count": 5, "lastUsed": now},
            "video:Gaussian Blur": {"count": 2, "lastUsed": now},
        }
        idle = frecency.build_idle_items(
            catalog,
            pins=["video:Transform"],
            usage=usage,
            limit=3,
            now_ts=now,
        )
        self.assertEqual([i["name"] for i in idle], ["Transform", "Lumetri Color", "Parametric EQ"])
        self.assertEqual([i["_idleKind"] for i in idle], ["pinned", "frequent", "frequent"])


class PhaseASearchAndViewModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        data = Path(self.tmp.name)
        self.settings_file = data / "settings.json"
        self.paths = dataclasses.replace(
            app.DataPaths(),
            data_dir=data,
            uxp_transitions_file=data / "uxp_video_transitions.json",
            uxp_favorites_file=data / "uxp_favorites.json",
            uxp_effects_file=data / "uxp_effects.json",
            uxp_project_items_file=data / "uxp_project_items.json",
            uxp_presets_file=data / "uxp_presets.json",
        )
        (data / "uxp_effects.json").write_text(
            json.dumps({
                "effects": [
                    {"name": "Gaussian Blur", "category": "Blur & Sharpen", "type": "video"},
                    {"name": "Directional Blur", "category": "Blur & Sharpen", "type": "video"},
                    {"name": "Fast Box Blur", "category": "Blur & Sharpen", "type": "video"},
                    {"name": "Impact Dissolve", "category": "Film Impact", "type": "transition_video"},
                ]
            }),
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_multi_token_out_of_order_search_matches_and_highlights(self):
        with mock.patch.object(app, "SETTINGS_FILE", self.settings_file):
            app._settings_cache = None
            loader = app.EffectsLoader(self.paths)
            result = loader.search("blur gaus")
            self.assertGreaterEqual(len(result.items), 1)
            self.assertEqual(result.items[0]["name"], "Gaussian Blur")
            self.assertGreaterEqual(result.match_infos[0].score, 750.0)

    def test_frecency_promotes_frequently_used_item_within_same_tier(self):
        with mock.patch.object(app, "SETTINGS_FILE", self.settings_file):
            app._settings_cache = None
            loader = app.EffectsLoader(self.paths)
            # Without usage, all three "* Blur" items tie on Tier 3 (token prefix "blur"),
            # so shortest name ("Gaussian Blur" / "Fast Box Blur") wins over "Directional Blur".
            before = [item["name"] for item in loader.search("blur").items]
            self.assertNotEqual(before[0], "Directional Blur")

            for _ in range(5):
                app.record_item_usage({"type": "video", "name": "Directional Blur"})

            after = [item["name"] for item in loader.search("blur").items]
            self.assertEqual(after[0], "Directional Blur")

    def test_slash_command_hints_and_idle_pins_in_view_model(self):
        with mock.patch.object(app, "SETTINGS_FILE", self.settings_file):
            app._settings_cache = None
            loader = app.EffectsLoader(self.paths)
            services = app.AppQueryServices(loader)
            vm = PaletteViewModel(services)

            # Empty query with no pins/usage stays idle.
            vm.set_query("")
            self.assertEqual(vm.viewState, "idle")

            # Typing "/" shows slash command hints.
            vm.set_query("/")
            self.assertEqual(vm.viewState, "results")
            self.assertGreaterEqual(vm.results.rowCount(), 6)
            self.assertEqual(vm.results.payload_at(0)["type"], "slash_command")

            # Pinning an item makes it show up in idle state with Alt+1 shortcut hint.
            vm.set_query("Gaussian")
            self.assertEqual(vm.results.rowCount(), 1)
            vm.toggle_pin_selected()
            vm.set_query("")
            self.assertEqual(vm.viewState, "results")
            self.assertEqual(vm.results.rowCount(), 1)
            idx0 = vm.results.index(0, 0)
            self.assertTrue(vm.results.data(idx0, ResultsModel.IsPinnedRole))
            self.assertEqual(vm.results.data(idx0, ResultsModel.ShortcutHintRole), "Alt+1")


if __name__ == "__main__":
    unittest.main()
