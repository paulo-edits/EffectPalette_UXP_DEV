"""Off-host tests for the companion's catalog loader, search index and pure helpers (app.py)."""

from __future__ import annotations

import dataclasses
import json
import tempfile
import unittest
from pathlib import Path

import app


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


class LoaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        data = Path(self.tmp.name)
        self.paths = dataclasses.replace(
            app.DataPaths(),
            data_dir=data,
            uxp_transitions_file=data / "uxp_video_transitions.json",
            uxp_favorites_file=data / "uxp_favorites.json",
            uxp_effects_file=data / "uxp_effects.json",
            uxp_project_items_file=data / "uxp_project_items.json",
            uxp_presets_file=data / "uxp_presets.json",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_fallback_until_the_plugin_has_written_a_catalog(self):
        loader = app.EffectsLoader(self.paths)
        self.assertEqual(loader.source, "fallback")
        self.assertEqual(loader.snapshot.connection_state, "offline")
        self.assertEqual(loader.count, len(app.FALLBACK_EFFECTS))
        self.assertEqual(loader.preset_count, 0)

    def test_uxp_catalogs_are_the_only_source(self):
        write_json(self.paths.uxp_effects_file, {"effects": [
            {"name": "Gaussian Blur", "category": "Video", "type": "video"},
            {"name": "Reverb", "category": "Audio", "type": "audio"},
            {"name": "ignored", "category": "x", "type": "transition_audio"},
        ]})
        write_json(self.paths.uxp_transitions_file, {"transitions": [
            {"name": "(Adobe) Cross Dissolve", "matchName": "ADBE Cross Dissolve"},
            {"name": "missing matchName"},
        ]})
        write_json(self.paths.uxp_presets_file, {"presets": [{"name": "Zoom In", "category": "Presets"}]})
        write_json(self.paths.uxp_project_items_file, {"items": [{"name": "Clip A", "treePath": "/Clip A"}]})
        write_json(self.paths.uxp_favorites_file, {"items": [{"name": "Logo", "mediaPath": "C:/logo.png"}]})

        loader = app.EffectsLoader(self.paths)
        self.assertEqual(loader.source, "uxp")
        self.assertEqual(loader.snapshot.connection_state, "connected")
        names = {item["name"]: item for item in loader.snapshot.effects}
        self.assertEqual(set(names), {"Gaussian Blur", "Reverb", "(Adobe) Cross Dissolve"})
        self.assertEqual(names["(Adobe) Cross Dissolve"]["matchName"], "ADBE Cross Dissolve")
        self.assertEqual(loader.preset_count, 1)
        self.assertEqual(loader.project_item_count, 1)
        self.assertEqual(loader.favorite_item_count, 1)
        self.assertEqual(loader.generic_item_count, len(app.GENERIC_ITEMS))
        self.assertEqual(loader.snapshot.load_issues, ())

    def test_corrupt_catalog_is_reported_not_fatal(self):
        self.paths.uxp_effects_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.uxp_effects_file.write_text("{not json", encoding="utf-8")
        write_json(self.paths.uxp_transitions_file, {"transitions": [{"name": "Dip", "matchName": "ADBE Dip"}]})
        loader = app.EffectsLoader(self.paths)
        self.assertEqual(loader.source, "uxp")
        self.assertEqual(loader.snapshot.connection_state, "problem")
        self.assertTrue(any(issue.startswith("effects:") for issue in loader.snapshot.load_issues))

    def test_reload_tracks_file_changes(self):
        loader = app.EffectsLoader(self.paths)
        self.assertFalse(loader.needs_reload())
        write_json(self.paths.uxp_effects_file, {"effects": [{"name": "Sharpen", "type": "video"}]})
        self.assertTrue(loader.needs_reload())

    def test_search_tiers(self):
        write_json(self.paths.uxp_effects_file, {"effects": [
            {"name": "Gaussian Blur", "type": "video"},
            {"name": "Directional Blur", "type": "video"},
            {"name": "Blur", "type": "video"},
            {"name": "Sharpen", "type": "video"},
            {"name": "Reverb", "type": "audio"},
        ]})
        loader = app.EffectsLoader(self.paths)
        result = loader.search("blur")
        names = [item["name"] for item in result.items]
        self.assertEqual(names[0], "Blur", "exact name ranks first")
        self.assertIn("Gaussian Blur", names)
        self.assertIn("Directional Blur", names)
        self.assertNotIn("Sharpen", names)
        self.assertEqual(result.total_count, 3)
        self.assertEqual(result.visible_count, 3)
        self.assertEqual(len(result.match_infos), 3)

        audio_only = loader.search("re", type_filters={"audio"})
        self.assertEqual([item["name"] for item in audio_only.items], ["Reverb"])
        self.assertEqual(loader.search("   ").total_count, 0)


class HelperTests(unittest.TestCase):
    def test_parse_slash_command(self):
        self.assertEqual(app.parse_slash_command("/v blur"), ("blur", "Video", True))
        self.assertEqual(app.parse_slash_command("/all blur")[1], None)
        query, category, matched = app.parse_slash_command("blur")
        self.assertEqual((query, matched), ("blur", False))

    def test_alias_resolution(self):
        entries = [{"alias": "gb", "target": "Gaussian Blur"}]
        self.assertEqual(app.resolve_alias_query("gb", entries), "Gaussian Blur")
        self.assertEqual(app.resolve_alias_query("GB ", entries), "Gaussian Blur")
        self.assertEqual(app.resolve_alias_query("other", entries), "other")

    def test_result_row_model(self):
        preset = app.build_result_row_model({"name": "Zoom", "type": "preset", "category": "Presets"})
        self.assertEqual((preset.type_label, preset.icon_kind, preset.subtitle), ("Preset", "preset", "Presets"))
        self.assertFalse(preset.is_favorite)
        favorite = app.build_result_row_model({"name": "Logo", "type": "favorite_item", "sourceTreePath": "/Logos"})
        self.assertTrue(favorite.is_favorite)
        self.assertEqual(favorite.subtitle, "/Logos")
        label = app.build_result_row_model({"name": "Violet", "type": "label_color", "labelColor": "#ff00ff"})
        self.assertEqual(label.accent_color, "#ff00ff")

    def test_apply_status_timeout_uses_adapter_table_plus_grace(self):
        self.assertEqual(
            app.apply_status_timeout_ms({"type": "preset"}),
            app.timeout_seconds_for_effect({"type": "preset"}) * 1000.0 + app.APPLY_STATUS_TIMEOUT_GRACE_MS,
        )

    def test_format_apply_failure_maps_known_codes(self):
        self.assertEqual(app.format_apply_failure("error_no_selection"), app.tr("bridge_error_no_selection"))
        self.assertEqual(app.format_apply_failure("error_something_new"), app.tr("bridge_error_generic"))
        self.assertEqual(app.format_apply_failure(None), app.tr("status_no_response"))

    def test_resolve_nest_mode(self):
        class Adapter:
            def __init__(self, answer):
                self.answer = answer

            def has_multi_track_audio_selection(self):
                return self.answer

        original = app.find_premiere_command_shortcut
        try:
            app.find_premiere_command_shortcut = lambda name: (object(), Path("profile.kys"))
            self.assertEqual(app.resolve_nest_mode("api"), "api")
            self.assertEqual(app.resolve_nest_mode("premiere"), "premiere")
            self.assertEqual(app.resolve_nest_mode("auto", Adapter(True)), "api")
            self.assertEqual(app.resolve_nest_mode("auto", Adapter(False)), "premiere")
            self.assertEqual(app.resolve_nest_mode("auto", Adapter(None)), "premiere")
            app.find_premiere_command_shortcut = lambda name: (None, None)
            self.assertEqual(app.resolve_nest_mode("auto", Adapter(False)), "api")
        finally:
            app.find_premiere_command_shortcut = original

    def test_no_cep_bridge_left(self):
        for name in ("PremiereExecutionAdapter", "send_command", "read_bridge_status", "BRIDGE_FILE", "EffectPalette", "tk"):
            self.assertFalse(hasattr(app, name), f"{name} should be gone")


class RowIconTests(unittest.TestCase):
    """Each item type gets its own icon, and transitions their own colour."""

    ICONS = {
        "video": "fx",
        "audio": "audio",
        "transition_video": "transition",
        "transition_audio": "transition",
        "preset": "preset",
        "project_item": "project",
        "generic_item": "favorite",
        "favorite_item": "favorite",
        "timeline_action": "layers",
        "label_group_action": "label",
        "label_color": "label",
    }

    def setUp(self):
        self.original = app.CURRENT_LANGUAGE

    def tearDown(self):
        app.apply_language(self.original)

    def test_each_type_gets_its_own_icon(self):
        for item_type, expected in self.ICONS.items():
            row = app.build_result_row_model({"name": "X", "type": item_type, "labelColor": "#A17FE0"})
            self.assertEqual(row.icon_kind, expected, item_type)

    def test_transitions_have_their_own_colour(self):
        # They used to share the neutral "all" key with actions and labels.
        colour = app.get_filter_palette_color(
            app.build_result_row_model({"name": "X", "type": "transition_video"}).accent_kind)
        others = {app.get_filter_palette_color(key) for key in ("Todos", "Video", "Audio")}
        self.assertNotIn(colour, others)

    def test_internal_category_subtitles_are_translated(self):
        # GENERIC_ITEMS carry the internal "Favoritos" key as their category.
        app.apply_language("en")
        row = app.build_result_row_model({"name": "Adjustment Layer", "type": "generic_item",
                                          "category": "Favoritos"})
        self.assertEqual(row.subtitle, "Favorites")
        effect = app.build_result_row_model({"name": "X", "type": "video", "category": "Blur & Sharpen"})
        self.assertEqual(effect.subtitle, "Blur & Sharpen")

    def test_internal_keys_inside_a_path_are_translated(self):
        # The transitions catalog files items under "Transicoes > Video".
        app.apply_language("en")
        row = app.build_result_row_model({"name": "Split", "type": "transition_video",
                                          "category": "Transicoes > Video"})
        self.assertEqual(row.subtitle, "Transitions > Video")
        preset = app.build_result_row_model({"name": "Look", "type": "preset",
                                             "category": "1. Finzar > 2. Character Animation"})
        self.assertEqual(preset.subtitle, "1. Finzar > 2. Character Animation")


class BetaToolingRemovedTests(unittest.TestCase):
    """The debug window and the beta-report tooling are gone; errors go to app_log."""

    def test_beta_report_module_is_gone(self):
        import importlib.util
        self.assertIsNone(importlib.util.find_spec("beta_report"))

    def test_debug_window_and_beta_prompts_are_gone(self):
        for name in ("QtDebugWindow", "create_debug_window", "ENABLE_DEBUG_HOTKEY",
                     "BETA_FEEDBACK_MIN_OPEN_SECONDS", "PREMIERE_MONITOR_INTERVAL_MS"):
            self.assertFalse(hasattr(app, name), name)
        for name in ("_start_premiere_monitor", "_monitor_premiere_shutdown",
                     "_show_beta_feedback_dialog", "show_message"):
            self.assertFalse(hasattr(app.QtEffectPalette, name), name)
        for key in ("tray_debug_window", "tray_generate_beta_report", "tray_open_report_folder"):
            self.assertNotIn(key, app.STRINGS)

    def test_tray_and_hotkeys_no_longer_take_a_debug_window(self):
        import inspect
        self.assertEqual(list(inspect.signature(app.SystemTrayController).parameters), ["palette"])
        self.assertEqual(list(inspect.signature(app.HotkeyListener).parameters), ["palette"])

    def test_errors_go_to_app_log(self):
        import app_log
        self.assertIs(app.app_log, app_log)


class LanguageSwitchTests(unittest.TestCase):
    """Picking a language in the tray reaches every palette string, with no restart."""

    PT_BADGES = {
        "preset": "Preset",
        "transition_video": "Transição",
        "project_item": "Projeto",
        "label_color": "Label",
        "label_group_action": "Ação",
        "timeline_action": "Ação",
        "favorite_item": "Favorito",
        "video": "Efeito",
    }

    def setUp(self):
        self.original = app.CURRENT_LANGUAGE

    def tearDown(self):
        app.apply_language(self.original)

    def _badge(self, item_type):
        return app.build_result_row_model({"name": "X", "type": item_type}).type_label

    def test_badges_follow_the_language(self):
        app.apply_language("en")
        self.assertEqual(self._badge("video"), "Effect")
        app.apply_language("pt")
        self.assertEqual(self._badge("video"), "Efeito")

    def test_every_badge_is_translated(self):
        app.apply_language("pt")
        for item_type, expected in self.PT_BADGES.items():
            self.assertEqual(self._badge(item_type), expected, item_type)

    def test_fallback_subtitles_use_the_display_label(self):
        # Items without a category of their own fall back to a category key, which
        # must be shown translated, not as the internal Portuguese key.
        app.apply_language("en")
        for item_type, expected in (("transition_video", "Transitions"), ("project_item", "Project"),
                                    ("favorite_item", "Favorites"), ("preset", "Presets")):
            subtitle = app.build_result_row_model({"name": "X", "type": item_type}).subtitle
            self.assertEqual(subtitle, expected, item_type)

    def test_apply_language_renames_the_nest_action(self):
        # TIMELINE_ACTIONS is built at import; its name must follow a later switch.
        for lang in ("pt", "en"):
            app.apply_language(lang)
            nest = next(a for a in app.TIMELINE_ACTIONS if a.get("action") == "nest")
            self.assertEqual(nest["name"], app.STRINGS["timeline_action_nest"][lang])

    def test_apply_language_never_saves_but_set_language_does(self):
        from unittest import mock
        other = "pt" if self.original != "pt" else "en"
        with mock.patch.object(app, "_save_language") as save:
            app.apply_language(other)
            save.assert_not_called()
            app.set_language(self.original)
            save.assert_called_once_with(self.original)

    def test_unknown_language_is_ignored(self):
        app.apply_language("xx")
        self.assertEqual(app.CURRENT_LANGUAGE, self.original)


class HotkeyParsingTests(unittest.TestCase):
    def test_win_modifier_and_numpad_keys(self):
        self.assertEqual(app.parse_hotkey_shortcut("Win+Num5"), (app.MOD_NOREPEAT | app.MOD_WIN, 0x65))
        self.assertEqual(app.parse_hotkey_shortcut("Ctrl+NumAdd"), (app.MOD_NOREPEAT | app.MOD_CONTROL, 0x6B))
        self.assertEqual(app.parse_hotkey_shortcut("Alt+AbntC1"), (app.MOD_NOREPEAT | app.MOD_ALT, 0xC1))

    def test_every_captured_combination_parses_back_to_its_key(self):
        import shortcut_keys
        for vk in range(0x100):
            text = shortcut_keys.shortcut_text(vk, ctrl=True, shift=True)
            if text is None:
                continue
            self.assertEqual(app.parse_hotkey_shortcut(text),
                             (app.MOD_NOREPEAT | app.MOD_CONTROL | app.MOD_SHIFT, vk), text)

    def test_keys_pynput_cannot_name_are_left_out_of_its_fallback(self):
        numpad = app.HotkeySpec(100, "n", app.MOD_NOREPEAT, 0x65, True, "custom_action")
        self.assertIsNone(app.hotkey_spec_to_pynput(numpad))
        win = app.HotkeySpec(101, "w", app.MOD_NOREPEAT | app.MOD_WIN, 0x41, True, "custom_action")
        self.assertEqual(app.hotkey_spec_to_pynput(win), "<cmd>+a")


class HotkeyRegistrationFailureTests(unittest.TestCase):
    def test_refused_custom_entries_are_reported_by_their_position(self):
        from unittest import mock
        with mock.patch.object(app, "load_custom_hotkey_specs", return_value=[]):
            listener = app.HotkeyListener(palette=None)

        class FakeUser32:
            def RegisterHotKey(self, hwnd, hotkey_id, modifiers, vk):
                return 0 if hotkey_id in (3, 102) else 1

        for spec_id in (1, 3, 100, 102):
            spec = app.HotkeySpec(spec_id, f"s{spec_id}", app.MOD_NOREPEAT, 0x41, True, "custom_action")
            listener._register_native_hotkey(FakeUser32(), spec)
        self.assertEqual(listener.failed_custom_entry_indexes(), (2,))


class FakeHotkeyUser32:
    def __init__(self, refused=()):
        self.refused = set(refused)
        self.held = set()

    def RegisterHotKey(self, hwnd, hotkey_id, modifiers, vk):
        if hotkey_id in self.refused or hotkey_id in self.held:
            return 0
        self.held.add(hotkey_id)
        return 1

    def UnregisterHotKey(self, hwnd, hotkey_id):
        self.held.discard(hotkey_id)
        return 1


class PremiereOnlyShortcutTests(unittest.TestCase):
    """A custom shortcut that acts only in Premiere must not take its keys from every other app."""

    def setUp(self):
        from unittest import mock
        with mock.patch.object(app, "load_custom_hotkey_specs", return_value=[
            app.HotkeySpec(100, "s", app.MOD_NOREPEAT, 0x53, True, "custom_action"),
            app.HotkeySpec(101, "f13", app.MOD_NOREPEAT, 0x7C, True, "custom_action"),
            app.HotkeySpec(102, "everywhere", app.MOD_NOREPEAT, 0x7D, False, "custom_action"),
        ]):
            self.listener = app.HotkeyListener(palette=None)
        self.user32 = FakeHotkeyUser32(refused={101})

    def _start(self):
        for spec in self.listener._specs:
            if self.listener._premiere_only(spec):
                self.listener._probe_native_hotkey(self.user32, spec)
            else:
                self.listener._register_native_hotkey(self.user32, spec)

    def test_premiere_only_shortcuts_are_probed_then_released(self):
        self._start()
        self.assertEqual(self.user32.held, {1, 3, 102})
        self.assertEqual(self.listener.failed_custom_entry_indexes(), (1,))

    def test_they_are_held_only_while_premiere_is_in_front(self):
        self._start()
        self.listener._arm_premiere_shortcuts(self.user32, True)
        self.assertEqual(self.user32.held, {1, 3, 100, 102})  # 101 was refused: never armed
        self.listener._arm_premiere_shortcuts(self.user32, False)
        self.assertEqual(self.user32.held, {1, 3, 102})

    def test_premiere_process_names(self):
        self.assertTrue(app.is_premiere_process_name("Adobe Premiere Pro.exe"))
        self.assertTrue(app.is_premiere_process_name("adobe premiere pro.exe"))
        self.assertFalse(app.is_premiere_process_name("chrome.exe"))
        self.assertFalse(app.is_premiere_process_name(None))


class PremiereConflictNamesTests(unittest.TestCase):
    def test_conflicts_carry_premieres_names(self):
        from unittest import mock

        class FakeNames:
            def name(self, command):
                return {"cmd.sequence.snap": "Snap in Timeline"}.get(command, command)

        conflicts = {(1, 83): ("cmd.sequence.snap", "cmd.sequence.snap")}
        with mock.patch.object(app, "load_premiere_shortcut_conflicts", return_value=conflicts), \
             mock.patch.object(app.premiere_names, "command_names", return_value=FakeNames()):
            self.assertEqual(app.AppSettingsServices(None).premiere_shortcut_conflicts(),
                             {(1, 83): ("Snap in Timeline",)})


class AppVersionTests(unittest.TestCase):
    def test_matches_the_plugin_manifest(self):
        manifest = json.loads((Path(app.__file__).resolve().parent.parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(app.APP_VERSION, manifest["version"])


class DiagnosticsTests(unittest.TestCase):
    def palette(self, failed=()):
        from types import SimpleNamespace
        listener = SimpleNamespace(
            _specs=[app.HotkeySpec(1, "toggle_palette", 0, 0x20, True, "toggle_palette"),
                    app.HotkeySpec(100, "x", 0, 0x7C, True, "custom_action")],
            _registered_hotkey_ids={1}, _failed_spec_ids=set(failed))
        adapter = SimpleNamespace(diagnostics=lambda: {"backend": "uxp", "authenticated": True, "port": 58756,
                                                       "listening": True, "preset_catalog_available": False})
        snapshot = SimpleNamespace(source="uxp", count=930, load_issues=())
        return SimpleNamespace(loader=SimpleNamespace(snapshot=snapshot), hotkey_listener=listener,
                               execution_adapter=adapter)

    def run_checks(self, palette):
        from unittest import mock
        with mock.patch.object(app, "premiere_is_running", return_value=False), \
             mock.patch.object(app, "find_premiere_command_shortcut", return_value=(None, None)):
            return {row["key"]: row for row in app.collect_diagnostics(palette)}

    def test_rows_are_translated_and_the_premiere_row_is_only_a_hint(self):
        rows = self.run_checks(self.palette())
        self.assertEqual(rows["premiere"]["name"], app.tr("diag_premiere"))
        self.assertFalse(rows["premiere"]["healthy"])
        self.assertEqual(rows["premiere"]["recommendation"], app.tr("diag_premiere_fix"))
        self.assertEqual(rows["premiere"]["action"], "")
        self.assertEqual(rows["preset_catalog"]["action"], "import_preset_catalog")

    def test_shortcuts_are_healthy_unless_windows_refused_one(self):
        self.assertTrue(self.run_checks(self.palette())["global_shortcuts"]["healthy"])
        self.assertFalse(self.run_checks(self.palette(failed={100}))["global_shortcuts"]["healthy"])


class OldDialogsRemovedTests(unittest.TestCase):
    """Settings, shortcuts, aliases and diagnostics live in the app window now."""

    def test_the_widget_dialogs_are_gone(self):
        for name in ("QtSettingsCenter", "QtHotkeyCatalogEditor", "QtAliasTargetPicker"):
            self.assertFalse(hasattr(app, name), name)
        for name in ("show_settings_center", "show_hotkey_editor"):
            self.assertFalse(hasattr(app.QtEffectPalette, name), name)
        for key in ("tray_app_window_preview", "tray_hotkeys_restart"):
            self.assertNotIn(key, app.STRINGS)

    def test_the_tray_opens_the_app_window(self):
        opened = []

        class FakeRoot:
            def winfo_exists(self):
                return True

            def after(self, _delay, callback):
                callback()

        class FakePalette:
            root = FakeRoot()

            def show_app_window(self, section="general"):
                opened.append(section)

        tray = app.SystemTrayController(FakePalette())
        tray._show_settings()
        tray._edit_hotkeys()
        self.assertEqual(opened, ["general", "shortcuts"])


class SmokeTestModeTests(unittest.TestCase):
    """`app.py --smoke-test report.json` is how a packaged build proves its QML loads (the release
    exe has no console and writes no log). Run here from source, in its own process."""

    def test_the_self_check_loads_the_palette_and_every_section_cleanly(self):
        import os
        import subprocess
        import sys
        companion = Path(app.__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "smoke.json"
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
            result = subprocess.run([sys.executable, str(companion / "app.py"), "--smoke-test", str(report)],
                                    cwd=companion, env=env, capture_output=True, text=True, timeout=120)
            self.assertTrue(report.exists(), result.stdout[-1500:] + result.stderr[-1500:])
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual((result.returncode, data["error"], data["qml_warnings"]), (0, "", []))
            self.assertEqual(data["sections"], ["general", "shortcuts", "aliases", "diagnostics"])
            self.assertFalse(data["frozen"])


if __name__ == "__main__":
    unittest.main()
