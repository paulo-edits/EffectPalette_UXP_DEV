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

    def test_format_apply_failure_names_the_adapters_own_statuses(self):
        # These are what the companion itself produces; none of them is a plugin-side code.
        self.assertEqual(app.format_apply_failure("error_not_connected"), app.tr("apply_error_not_connected"))
        self.assertEqual(app.format_apply_failure("error_timeout"), app.tr("status_no_response"))
        self.assertEqual(app.format_apply_failure("error_identity_mismatch"), app.tr("apply_error_identity_mismatch"))
        self.assertEqual(app.format_apply_failure("error_catalog_not_ready"), app.tr("apply_error_catalog_not_ready"))
        self.assertEqual(app.format_apply_failure("error_effect_not_found"), app.tr("bridge_error_not_found"))
        self.assertEqual(app.format_apply_failure("error_transition_not_found"), app.tr("bridge_error_not_found"))
        self.assertEqual(app.format_apply_failure("error_not_applied"), app.tr("bridge_error_not_inserted"))

    def test_format_apply_failure_prefers_the_plugins_message(self):
        # The plugin wraps every thrown error as EXECUTION_FAILED; its message is the real reason.
        message = "Clip \"A001\" is shorter than the imported preset animation."
        self.assertEqual(app.format_apply_failure("error_execution_failed", message), message)
        self.assertEqual(app.format_apply_failure("error_execution_failed", ""), app.tr("bridge_error_generic"))
        # A named companion status wins over a message that came with it.
        self.assertEqual(app.format_apply_failure("error_not_connected", "ignored"), app.tr("apply_error_not_connected"))

    def test_every_listed_generic_item_can_be_applied(self):
        import uxp_execution_adapter as ux
        keys = [item["genericKey"] for item in app.GENERIC_ITEMS]
        self.assertIn("color_matte", keys, "Color Matte is now supported natively via File > New WM_COMMAND")
        self.assertIn("universal_counting_leader", keys)
        self.assertTrue(set(keys) <= ux._GENERIC_ITEM_KEYS_NATIVE_SUPPORTED, keys)

    def test_portuguese_strings_carry_their_accents(self):
        unaccented = ("Transicoes", "transicao", "Aplicacao", "aplicacao", " nao ", "sequencia", "Ingles",
                      "Portugues", "atualizacao", "selecao", "Metodo", "Automatico", "Posicao", "Inicio",
                      "extensao", "audio", "Video", "Audio", "video", "indisponivel", "disponivel")
        for key, entry in app.STRINGS.items():
            for word in unaccented:
                self.assertNotIn(word, f" {entry['pt']} ", f"{key!r}: {entry['pt']!r}")
        self.assertEqual(app.CATEGORY_DISPLAY_LABELS["Transicoes"]["pt"], "Transições")
        self.assertEqual(app.CATEGORY_DISPLAY_LABELS["Video"]["pt"], "Vídeo")
        self.assertEqual(app.CATEGORY_DISPLAY_LABELS["Audio"]["pt"], "Áudio")

    def test_widget_era_leftovers_are_gone(self):
        import window_control
        for key in ("nest_mode_label", "nest_mode_auto_desc", "transition_dialog_title", "transition_dialog_auto",
                    "nest_dialog_title", "section_coming_soon"):
            self.assertNotIn(key, app.STRINGS, key)
        for name in ("SURFACE_ALT", "ROW_BORDER", "ICON_BG", "REFRESH_BUTTON_BG", "CHIP_BG", "QT_INITIAL_RENDER_ROWS",
                     "QT_RENDER_CHUNK_ROWS", "WIDTH_MEASURE_SAMPLE", "SEARCH_FONT_SIZE", "BG2"):
            self.assertFalse(hasattr(app, name), name)
        # QML computes row, tab and dot colours itself (Theme.qml, ResultRow.qml); these built them
        # for the deleted widget palette and had no caller left, in app.py or anywhere else.
        for name in ("get_pill_visual_tokens", "get_row_visual_tokens", "get_connection_state_tokens",
                     "get_reload_icon_glyph", "ease_out_expo", "ease_in_expo", "blend_colors",
                     "hex_to_rgb", "rgb_to_hex"):
            self.assertFalse(hasattr(app, name), name)
        # The surface/text/semantic palette lives in Theme.qml now; these were its widget copy.
        for name in ("BG", "BORDER", "TEXT", "TEXT_MUTED", "ACCENT", "GREEN", "ORANGE", "OFFLINE"):
            self.assertFalse(hasattr(app, name), name)
        self.assertFalse(hasattr(window_control, "WidgetWindowAdapter"))

    def test_the_colours_qml_still_asks_python_for_are_kept(self):
        # PaletteMetrics.accentFor (qml_host) is the one surviving caller into app's colour code.
        self.assertTrue(app.get_filter_palette_color(app.filter_key_for_item_type("preset")).startswith("#"))
        self.assertEqual(app.derive_connection_state(source="fallback", load_issues=()), "offline")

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
        "generic_item": "layers",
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

    def run_checks(self, palette, kys_file=None, bound=frozenset()):
        from unittest import mock
        with mock.patch.object(app, "premiere_is_running", return_value=False), \
             mock.patch.object(app, "find_premiere_kys_file", return_value=kys_file), \
             mock.patch.object(app, "bound_premiere_commands", return_value=frozenset(bound)):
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

    def test_the_profile_row_is_about_the_profile_and_the_bindings_row_about_the_bindings(self):
        # A saved .kys with nothing provisioned yet: the profile exists, the bindings do not.
        rows = self.run_checks(self.palette(), kys_file=Path("C:/kys/Custom.kys"))
        self.assertTrue(rows["shortcut_profile"]["healthy"])
        self.assertIn("Custom.kys", rows["shortcut_profile"]["details"])
        self.assertFalse(rows["premiere_bindings"]["healthy"])
        self.assertEqual(rows["premiere_bindings"]["action"], "configure_premiere_bindings")
        self.assertEqual(rows["premiere_bindings"]["recommendation"], app.tr("diag_premiere_bindings_fix"))
        self.assertEqual(rows["premiere_bindings"]["details"],
                         app.tr("diag_bindings_details", bound=0, total=len(app.REQUIRED_PREMIERE_COMMANDS)))
        # No profile at all: both rows need attention.
        rows = self.run_checks(self.palette())
        self.assertFalse(rows["shortcut_profile"]["healthy"])
        # Everything provisioned (the installer's script ran): both healthy.
        rows = self.run_checks(self.palette(), kys_file=Path("C:/kys/Custom.kys"), bound=app.REQUIRED_PREMIERE_COMMANDS)
        self.assertTrue(rows["premiere_bindings"]["healthy"])
        self.assertEqual(rows["premiere_bindings"]["action"], "")
        self.assertEqual(rows["premiere_bindings"]["recommendation"], app.tr("diag_ready"))

    def test_configure_premiere_bindings_diagnostic_action(self):
        from types import SimpleNamespace
        from unittest import mock
        scheduled = []
        fake_palette = SimpleNamespace(
            schedule_configure_premiere_bindings=lambda: scheduled.append(True),
        )
        services = app.AppSettingsServices(fake_palette)
        kys_path = Path("C:/kys/Custom.kys")
        with mock.patch.object(app, "find_premiere_kys_file", return_value=kys_path), \
             mock.patch.object(app, "premiere_is_running", return_value=True):
            note = services.run_diagnostic_action("configure_premiere_bindings")
        self.assertEqual(scheduled, [True])
        self.assertEqual(note, app.tr("diag_bindings_waiting_close"))

        with mock.patch.object(app, "find_premiere_kys_file", return_value=kys_path), \
             mock.patch.object(app, "premiere_is_running", return_value=False), \
             mock.patch.object(app.premiere_kys, "configure_kys_file", return_value={"added": 18}) as cfg:
            note = services.run_diagnostic_action("configure_premiere_bindings")
        cfg.assert_called_once_with(kys_path)
        self.assertIn("18", note)
        self.assertIn("Custom.kys", note)

    def test_watched_data_files_includes_transitions(self):
        self.assertIn(app.UXP_TRANSITIONS_FILE.name, app.WATCHED_DATA_FILES)

    def test_settings_cache_invalidates_on_save_and_path_change(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            settings_a = Path(tmp) / "a.json"
            settings_b = Path(tmp) / "b.json"
            app._settings_cache = None
            with mock.patch.object(app, "SETTINGS_FILE", settings_a):
                app._save_settings_data({"language": "pt"})
                self.assertEqual(app._load_settings_data(), {"language": "pt"})
                # Mutating returned dict does not poison cache.
                d = app._load_settings_data()
                d["language"] = "xx"
                self.assertEqual(app._load_settings_data()["language"], "pt")
            with mock.patch.object(app, "SETTINGS_FILE", settings_b):
                self.assertEqual(app._load_settings_data(), {})
            app._settings_cache = None

    def test_required_premiere_commands_match_the_provisioning_script(self):
        script = (Path(app.__file__).resolve().parent.parent / "scripts" / "configure_premiere_shortcuts.ps1").read_text(encoding="utf-8")
        self.assertIn("cmd.clip.nestify", app.REQUIRED_PREMIERE_COMMANDS)
        self.assertIn("cmd.edit.labelgroup", app.REQUIRED_PREMIERE_COMMANDS)
        self.assertIn("cmd.sequence.addtracks", app.REQUIRED_PREMIERE_COMMANDS)
        self.assertEqual(sum(1 for c in app.REQUIRED_PREMIERE_COMMANDS if c.startswith("cmd.edit.label.")), 16)
        for command in ("cmd.clip.nestify", "cmd.edit.labelgroup", "cmd.sequence.addtracks"):
            self.assertIn(command, script)

    def test_core_shortcuts_roundtrip_and_disable_quit(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"
            app._settings_cache = None
            with mock.patch.object(app, "SETTINGS_FILE", settings_path):
                self.assertEqual(
                    app.load_core_shortcuts(),
                    {"paletteShortcut": "Ctrl+Space", "quitShortcut": "Ctrl+Q"},
                )
                app.save_core_shortcuts(palette_shortcut="Ctrl+Shift+P", quit_shortcut="")
                self.assertEqual(
                    app.load_core_shortcuts(),
                    {"paletteShortcut": "Ctrl+Shift+P", "quitShortcut": ""},
                )
            app._settings_cache = None

    def test_custom_favorites_merge_and_deduplicate_with_uxp_favorites(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            paths = dataclasses.replace(
                app.DataPaths(),
                data_dir=data,
                uxp_transitions_file=data / "uxp_video_transitions.json",
                uxp_favorites_file=data / "uxp_favorites.json",
                uxp_effects_file=data / "uxp_effects.json",
                uxp_project_items_file=data / "uxp_project_items.json",
                uxp_presets_file=data / "uxp_presets.json",
                custom_favorites_file=data / "custom_favorites.json",
            )
            write_json(paths.uxp_effects_file, {"effects": [{"name": "Blur", "type": "video"}]})
            write_json(paths.uxp_favorites_file, {"items": [
                {"name": "TemplateLogo", "mediaPath": r"C:\Assets\Logo.png", "favoriteType": "media"},
            ]})
            app.save_custom_favorites([
                {"name": "DupLogo", "mediaPath": r"C:\assets\logo.png"},
                {"name": "Whoosh", "mediaPath": r"D:\SFX\Whoosh.wav"},
            ], paths.custom_favorites_file)
            loader = app.EffectsLoader(paths)
            names = [item["name"] for item in loader.snapshot.favorite_items]
            self.assertEqual(names, ["TemplateLogo", "Whoosh"])

    def test_prfpset_change_handler_filters_target_filename(self):
        from types import SimpleNamespace
        from unittest import mock
        palette = mock.Mock()
        handler = app.PrfpsetFileChangeHandler(palette, "Effect Presets and Custom Items.prfpset")
        handler.on_any_event(SimpleNamespace(is_directory=False, src_path=r"C:\Adobe\other.kys", dest_path=""))
        palette.schedule_prfpset_refresh.assert_not_called()
        handler.on_any_event(SimpleNamespace(
            is_directory=False,
            src_path=r"C:\Adobe\Effect Presets and Custom Items.prfpset",
            dest_path="",
        ))
        palette.schedule_prfpset_refresh.assert_called_once()

    def test_uxp_execution_adapter_is_imported_with_custom_favorites_path(self):
        self.assertTrue(app.HAS_UXP_ADAPTER)
        self.assertIsNotNone(app.PremiereUxpExecutionAdapter)
        self.assertEqual(app.UXP_CUSTOM_FAVORITES_FILE.name, "custom_favorites.json")

    def test_pick_and_add_custom_favorites_uses_none_parent_and_persists(self):
        from types import SimpleNamespace
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            paths = dataclasses.replace(app.DataPaths(), data_dir=data, custom_favorites_file=data / "custom_favorites.json")
            loader = app.EffectsLoader(paths)
            root = mock.Mock()
            app_window = mock.Mock()  # stands in for a QQuickWindow (not a QWidget)
            palette = SimpleNamespace(loader=loader, root=root, app_window=app_window, _on_loader_snapshot_ready=lambda s: None)
            services = app.AppSettingsServices(palette)
            picked = [r"D:\SFX\Impact.wav"]
            with mock.patch.object(app.QtWidgets.QFileDialog, "getOpenFileNames", return_value=(picked, "Media")) as dlg:
                result = services.pick_and_add_custom_favorites()
            self.assertIsNone(dlg.call_args.args[0])
            self.assertEqual(result, [{"name": "Impact", "mediaPath": r"D:\SFX\Impact.wav"}])
            self.assertEqual(app.load_custom_favorites(paths.custom_favorites_file), result)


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
            self.assertEqual(data["sections"], ["general", "shortcuts", "aliases", "combos", "diagnostics"])
            self.assertFalse(data["frozen"])


if __name__ == "__main__":
    unittest.main()
