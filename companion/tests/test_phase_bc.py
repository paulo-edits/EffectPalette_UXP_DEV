"""Unit tests for Phase B (companion side) and Phase C:
- Parametric timeline commands (`op 50`, `sc 110`, `rot 90`, `rm Gaussian Blur`)
- Nest configurable bin & prefix
- Settings Export/Import JSON bundle (`settings_io.py`)
- Combos schema, catalog item conversion & CombosViewModel (`combos.py`)
- Premiere `.kys` Assistant inspection & backup restore (`premiere_kys.py`)
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import app
import combos
import premiere_kys
import settings_io
from settings_view_models import CombosViewModel


class ParametricCommandTests(unittest.TestCase):
    def test_op_sc_rot_and_rm_parse_cleanly(self):
        op = app.parse_parametric_command("op 50")
        self.assertEqual(op["action"], "set_intrinsic_param")
        self.assertEqual(op["param"], "opacity")
        self.assertEqual(op["value"], 50.0)

        sc = app.parse_parametric_command("sc 125.5")
        self.assertEqual(sc["param"], "scale")
        self.assertEqual(sc["value"], 125.5)

        rot = app.parse_parametric_command("rot -45")
        self.assertEqual(rot["param"], "rotation")
        self.assertEqual(rot["value"], -45.0)

        rm = app.parse_parametric_command("rm Gaussian Blur")
        self.assertEqual(rm["action"], "remove_effects")
        self.assertEqual(rm["effectName"], "Gaussian Blur")

        # Reserved scope words should fall through to normal TIMELINE_ACTIONS search.
        self.assertIsNone(app.parse_parametric_command("rm all"))
        self.assertIsNone(app.parse_parametric_command("blur"))


class NestPreferencesTests(unittest.TestCase):
    def test_load_and_save_nest_preferences(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            with mock.patch.object(app, "SETTINGS_FILE", settings_file):
                app._settings_cache = None
                self.assertEqual(
                    app.load_nest_preferences(),
                    {"nestBin": "Nested Clips", "nestPrefix": "FXN-"},
                )
                app.save_nest_preferences(nest_bin="01_Nests", nest_prefix="SHOT-")
                self.assertEqual(
                    app.load_nest_preferences(),
                    {"nestBin": "01_Nests", "nestPrefix": "SHOT-"},
                )


class SettingsIoTests(unittest.TestCase):
    def test_export_and_import_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle_path = Path(tmp) / "backup.json"
            settings_data = {
                "language": "pt",
                "app": {"animations": False, "nestBin": "Nests", "nestPrefix": "N-"},
                "aliases": [{"alias": "gb", "target": "Gaussian Blur"}],
                "combos": [{"id": "c1", "name": "Glow", "steps": [{"type": "video", "name": "Transform"}]}],
                "pins": ["video:Transform"],
            }
            favorites = [{"name": "Whoosh", "mediaPath": r"D:\SFX\Whoosh.wav", "category": "SFX", "favoriteType": "media"}]
            res = settings_io.export_settings_bundle(
                bundle_path, settings_data=settings_data, custom_favorites=favorites
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["favoritesCount"], 1)

            parsed_settings, parsed_favorites = settings_io.parse_settings_bundle(bundle_path)
            self.assertEqual(parsed_settings["language"], "pt")
            self.assertEqual(parsed_settings["pins"], ["video:Transform"])
            self.assertEqual(len(parsed_favorites), 1)
            self.assertEqual(parsed_favorites[0]["name"], "Whoosh")

    def test_invalid_bundle_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text('{"schemaVersion": 99, "settings": {}}', encoding="utf-8")
            with self.assertRaises(ValueError):
                settings_io.parse_settings_bundle(bad)


class CombosTests(unittest.TestCase):
    def test_sanitize_prevents_recursive_combos_and_empty_steps(self):
        raw = [
            {"name": "Valid", "steps": [{"type": "video", "name": "Transform"}, {"type": "combo", "name": "Self"}]},
            {"name": "Empty", "steps": []},
            {"name": "valid", "steps": [{"type": "video", "name": "Dup"}]},
        ]
        cleaned = combos.sanitize_combo_entries(raw)
        self.assertEqual(len(cleaned), 1)
        self.assertEqual(cleaned[0]["name"], "Valid")
        self.assertEqual([s["name"] for s in cleaned[0]["steps"]], ["Transform"])

        cat_item = combos.combo_to_catalog_item(cleaned[0])
        self.assertEqual(cat_item["type"], "combo")
        self.assertEqual(cat_item["name"], "Valid")

    def test_combos_view_model_add_pick_move_remove(self):
        class FakeComboServices:
            def __init__(self):
                self.saved = []

            def combo_entries(self):
                return []

            def save_combo_entries(self, entries):
                self.saved = list(entries)

            def combo_step_targets(self):
                return [
                    {"name": "Transform", "category": "Video", "kind": "video_effects",
                     "payload": {"type": "video", "name": "Transform"}},
                    {"name": "Gaussian Blur", "category": "Video", "kind": "video_effects",
                     "payload": {"type": "video", "name": "Gaussian Blur"}},
                ]

            def normalize(self, text):
                return " ".join(str(text or "").lower().split())

            def translate(self, key, **kwargs):
                return key

        services = FakeComboServices()
        vm = CombosViewModel(services)
        cid = vm.add_combo()
        self.assertTrue(vm.pickerOpen)
        vm.pick_step(0)
        vm.pick_step(1)
        self.assertEqual([s["name"] for s in vm.combos[0]["steps"]], ["Transform", "Gaussian Blur"])
        vm.move_step(cid, 1, -1)
        self.assertEqual([s["name"] for s in vm.combos[0]["steps"]], ["Gaussian Blur", "Transform"])
        vm.remove_step(cid, 0)
        self.assertEqual([s["name"] for s in vm.combos[0]["steps"]], ["Transform"])
        self.assertEqual(len(services.saved), 1)


class KysAssistantTests(unittest.TestCase):
    def test_inspect_list_and_restore_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            kys = Path(tmp) / "Profile.kys"
            kys.write_text(
                '<?xml version="1.0" encoding="utf-8"?><PremiereData><shortcuts><context.global>'
                '<item.1 Version="1"><virtualkey>2147483726</virtualkey>'
                '<modifier.ctrl>true</modifier.ctrl><modifier.alt>false</modifier.alt>'
                '<modifier.shift>false</modifier.shift><commandname>cmd.clip.nestify</commandname></item.1>'
                '</context.global></shortcuts></PremiereData>',
                encoding="utf-8",
            )
            before_rows = premiere_kys.inspect_kys_profile(kys)
            self.assertEqual(len(before_rows), 19)
            self.assertEqual(sum(1 for r in before_rows if r["bound"]), 1)

            cfg = premiere_kys.configure_kys_file(kys)
            self.assertEqual(cfg["added"], 18)
            backups = premiere_kys.list_kys_backups(kys)
            self.assertEqual(len(backups), 1)

            after_rows = premiere_kys.inspect_kys_profile(kys)
            self.assertEqual(sum(1 for r in after_rows if r["bound"]), 19)

            restored = premiere_kys.restore_kys_backup(kys, Path(backups[0]["path"]))
            self.assertTrue(restored["ok"])
            reverted_rows = premiere_kys.inspect_kys_profile(kys)
            self.assertEqual(sum(1 for r in reverted_rows if r["bound"]), 1)


if __name__ == "__main__":
    unittest.main()
