"""The app window's section view-models, headless, against a fake services object."""

from __future__ import annotations

import unittest

from settings_view_models import (ASSIGNED_ONLY, AliasesViewModel, DiagnosticsViewModel, GeneralSettingsViewModel,
                                  ShortcutsViewModel)


class FakeSettingsServices:
    FAKE_KEYS = ({chr(c) for c in range(ord("A"), ord("Z") + 1)} | {str(d) for d in range(10)}
                 | {f"F{n}" for n in range(1, 25)} | {"Space", "Num5", "NumAdd"})

    def __init__(self):
        self.language = "en"
        self.prefs = {"animations": True, "reconstructEasing": True}
        self.startup = False
        self.startup_allowed = True
        self.calls = []
        self.labels = [{"name": "Violet", "labelIndex": 0}, {"name": "Iris", "labelIndex": 1}]
        self.aliases = [{"alias": "gb", "target": "Gaussian Blur"}]
        self.items = [
            {"type": "video", "name": "Gaussian Blur", "category": "Blur & Sharpen"},
            {"type": "audio", "name": "DeNoise", "category": "Noise Reduction"},
            {"type": "transition_video", "name": "Cross Dissolve", "category": "Dissolve"},
            {"type": "preset", "name": "Warm Glow", "category": "Presets"},
            {"type": "project_item", "name": "Interview A"},
        ]
        self.hotkeys = []
        self.premiere = {}
        self.refused_positions = ()
        self.checks = [
            {"key": "premiere", "name": "diag_premiere", "healthy": True, "details": "", "recommendation": "diag_ready", "action": ""},
            {"key": "catalog", "name": "diag_catalog", "healthy": False, "details": "", "recommendation": "diag_catalog_fix", "action": "refresh_catalog"},
            {"key": "global_shortcuts", "name": "diag_global_shortcuts", "healthy": True, "details": "", "recommendation": "diag_ready", "action": "edit_shortcuts"},
            {"key": "preset_catalog", "name": "diag_preset_catalog", "healthy": False, "details": "", "recommendation": "diag_preset_catalog_fix", "action": "import_preset_catalog"},
        ]
        self.plugin_connected = True
        self.log = ""
        self.core_shortcuts = {"paletteShortcut": "Ctrl+Space", "quitShortcut": "Ctrl+Q"}
        self.core_refused = (False, False)
        self.template_path = r"C:\assets\template_project.prproj"
        self.open_template_ok = True
        self.favorites_total = 2
        self.custom_favorite_entries = []
        self.picked_favorites = []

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

    def load_core_shortcuts(self):
        return dict(self.core_shortcuts)

    def save_core_shortcuts(self, *, palette_shortcut, quit_shortcut):
        self.calls.append(("save_core_shortcuts", palette_shortcut, quit_shortcut))
        self.core_shortcuts = {"paletteShortcut": palette_shortcut, "quitShortcut": quit_shortcut}
        return tuple(self.core_refused)

    def favorites_count(self):
        return self.favorites_total + len(self.custom_favorite_entries)

    def template_project_path(self):
        return self.template_path

    def open_template_project(self):
        self.calls.append(("open_template_project",))
        return self.open_template_ok

    def open_template_folder(self):
        self.calls.append(("open_template_folder",))
        return self.open_template_ok

    def custom_favorites(self):
        return [dict(entry) for entry in self.custom_favorite_entries]

    def pick_and_add_custom_favorites(self):
        self.calls.append(("pick_and_add_custom_favorites",))
        self.custom_favorite_entries.extend(dict(entry) for entry in self.picked_favorites)
        return self.custom_favorites()

    def remove_custom_favorite(self, media_path):
        self.calls.append(("remove_custom_favorite", media_path))
        self.custom_favorite_entries = [
            entry for entry in self.custom_favorite_entries if entry.get("mediaPath") != media_path
        ]
        return self.custom_favorites()

    def premiere_labels(self):
        return list(self.labels)

    def alias_entries(self):
        return list(self.aliases)

    def catalog_items(self):
        return list(self.items)

    def hotkey_entries(self):
        return [dict(entry) for entry in self.hotkeys]

    def save_hotkey_entries(self, entries):
        self.calls.append(("save_hotkey_entries", [entry["shortcut"] for entry in entries]))
        self.hotkeys = [dict(entry) for entry in entries]

    def reload_hotkeys(self):
        self.calls.append(("reload_hotkeys",))
        return tuple(self.refused_positions)

    def premiere_shortcut_conflicts(self):
        return dict(self.premiere)

    def parse_shortcut(self, text):
        parts = [part for part in str(text or "").split("+") if part]
        if not parts or parts[-1] not in self.FAKE_KEYS:
            return None
        if any(part not in ("Ctrl", "Alt", "Shift", "Win") for part in parts[:-1]):
            return None
        return tuple(sorted(parts[:-1])), parts[-1]

    def normalize(self, text):
        return " ".join(str(text or "").lower().split())

    def translate(self, key, **kwargs):
        if not kwargs:
            return key
        return key + "|" + "|".join(f"{name}={value}" for name, value in sorted(kwargs.items()))

    def save_alias_entries(self, entries):
        self.calls.append(("save_alias_entries", [(entry["alias"], entry["target"]) for entry in entries]))
        self.aliases = [dict(entry) for entry in entries]

    def alias_target_exists(self, target, entries):
        chain = {self.normalize(entry["alias"]): entry["target"] for entry in entries}
        resolved, seen = target, set()
        while self.normalize(resolved) in chain and self.normalize(resolved) not in seen:
            seen.add(self.normalize(resolved))
            resolved = chain[self.normalize(resolved)]
        known = {self.normalize(item["name"]) for item in self.items if item["type"] != "project_item"}
        return self.normalize(resolved) in known

    def alias_targets(self):
        kinds = {"video": "video_effects", "audio": "audio_effects", "transition_video": "transitions",
                 "preset": "presets"}
        return [{"name": item["name"], "category": item.get("category", ""), "query": item["name"],
                 "kind": kinds[item["type"]]} for item in self.items if item["type"] in kinds]

    def diagnostics(self):
        return [dict(check) for check in self.checks]

    def run_diagnostic_action(self, action):
        self.calls.append(("run_diagnostic_action", action))
        return "diag_import_done" if action == "import_preset_catalog" else ""

    def reload_catalogs(self):
        self.calls.append(("reload_catalogs",))
        return self.plugin_connected

    def app_version(self):
        return "0.54.0"

    def log_path(self):
        return self.log

    def open_log(self):
        self.calls.append(("open_log",))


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

    def test_core_shortcuts_assign_conflict_and_disable_quit(self):
        self.assertEqual(self.vm.paletteShortcut, "Ctrl+Space")
        self.assertEqual(self.vm.quitShortcut, "Ctrl+Q")
        self.vm.assign_core_shortcut("palette", "Ctrl+Shift+P")
        self.assertEqual(self.vm.paletteShortcut, "Ctrl+Shift+P")
        self.assertEqual(self.services.calls[-1], ("save_core_shortcuts", "Ctrl+Shift+P", "Ctrl+Q"))
        self.vm.assign_core_shortcut("quit", "Ctrl+Shift+P")
        self.assertIn("settings_shortcut_conflict", self.vm.quitShortcutError)
        self.assertEqual(self.vm.quitShortcut, "Ctrl+Q")
        self.vm.clear_quit_shortcut()
        self.assertEqual(self.vm.quitShortcut, "")
        self.assertEqual(self.services.calls[-1], ("save_core_shortcuts", "Ctrl+Shift+P", ""))

    def test_favorites_actions_and_missing_template_error(self):
        self.services.picked_favorites = [{"name": "Whoosh", "mediaPath": r"D:\SFX\Whoosh.wav"}]
        self.vm.add_custom_favorite()
        self.assertEqual(len(self.vm.customFavorites), 1)
        self.assertEqual(self.vm.favoritesSummary, "settings_favorites_summary|count=3")
        self.vm.remove_custom_favorite(r"D:\SFX\Whoosh.wav")
        self.assertEqual(self.vm.customFavorites, [])
        self.services.open_template_ok = False
        self.vm.open_template_project()
        self.assertEqual(self.vm.favoritesError, "settings_favorites_template_missing")


class ShortcutsViewModelTests(unittest.TestCase):
    def setUp(self):
        self.services = FakeSettingsServices()
        self.vm = ShortcutsViewModel(self.services)

    def rows(self):
        return self.vm.model.rows()

    def names(self):
        return [row["name"] for row in self.rows()]

    def key(self, name):
        return next(row["key"] for row in self.rows() if row["name"] == name)

    def row(self, name):
        return next(row for row in self.rows() if row["name"] == name)

    def test_catalog_matches_todays_editor(self):
        self.assertEqual(sorted(self.names()), sorted([
            "shortcut_action_open_palette", "shortcut_action_nest", "label_select_group", "Violet", "Iris",
            "gb", "Gaussian Blur", "DeNoise", "Cross Dissolve", "Warm Glow"]))
        self.assertEqual(self.row("gb")["category"], "shortcuts_cat_aliases")
        self.assertEqual(self.vm.summary, "shortcuts_summary|assigned=0|count=10")

    def test_sorted_by_category_then_name(self):
        self.assertEqual(self.names(), [
            "gb", "DeNoise", "shortcut_action_nest", "shortcut_action_open_palette", "Iris",
            "label_select_group", "Violet", "Warm Glow", "Cross Dissolve", "Gaussian Blur"])

    def test_orphaned_shortcut_kept_under_custom_and_project_items_dropped(self):
        self.services.hotkeys = [
            {"name": "Old alias", "shortcut": "F14", "action": {"type": "apply_search", "query": "zz"}},
            {"name": "Interview", "shortcut": "F15", "action": {"type": "apply_search", "query": "Interview A"}},
        ]
        self.vm.refresh()
        self.assertEqual(self.row("Old alias")["category"], "shortcuts_cat_custom")
        self.assertEqual(self.row("Old alias")["shortcut"], "F14")
        self.assertNotIn("Interview", self.names())

    def test_search_needs_every_token_across_name_category_and_description(self):
        self.vm.set_query("blur gauss")
        self.assertEqual(self.names(), ["gb", "Gaussian Blur"])  # the alias matches through its target
        self.vm.set_query("sharpen")  # the effect's own category (its description)
        self.assertEqual(self.names(), ["Gaussian Blur"])
        self.vm.set_query("")
        self.assertEqual(len(self.rows()), 10)

    def test_category_filter_and_assigned_only(self):
        codes = [entry["code"] for entry in self.vm.categories]
        self.assertEqual(codes[0], "")
        self.assertEqual(codes[-1], ASSIGNED_ONLY)
        self.vm.set_category("labels")
        self.assertEqual(self.names(), ["Iris", "label_select_group", "Violet"])
        self.assertEqual(self.vm.categoryIndex, codes.index("labels"))
        self.vm.set_category("")
        self.vm.assign(self.key("DeNoise"), "F13")
        self.vm.set_category(ASSIGNED_ONLY)
        self.assertEqual(self.names(), ["DeNoise"])

    def test_captured_combination_is_assigned_and_saved_after_the_delay(self):
        key = self.key("Gaussian Blur")
        self.vm.begin_capture(key)
        self.assertTrue(self.vm.capturing)
        self.assertEqual(self.vm.capturingKey, key)
        self.vm.handle_key(0x7C, ctrl=True, alt=False, shift=False, win=False)
        self.assertFalse(self.vm.capturing)
        self.assertEqual(self.row("Gaussian Blur")["shortcut"], "Ctrl+F13")
        self.assertEqual(self.services.calls, [])
        self.assertTrue(self.vm.save_pending)
        self.vm.flush()
        self.assertEqual(self.services.calls, [("save_hotkey_entries", ["Ctrl+F13"]), ("reload_hotkeys",)])
        self.assertEqual(self.services.hotkeys, [{
            "name": "Gaussian Blur", "shortcut": "Ctrl+F13", "enabled": True, "requiresPremiereFocus": True,
            "action": {"type": "apply_search", "query": "Gaussian Blur"}}])
        self.assertFalse(self.vm.save_pending)

    def test_quick_edits_coalesce_into_one_save(self):
        self.vm.assign(self.key("DeNoise"), "F13")
        self.vm.assign(self.key("Cross Dissolve"), "F14")
        self.vm.flush()
        self.assertEqual(self.services.calls, [("save_hotkey_entries", ["F13", "F14"]), ("reload_hotkeys",)])
        self.assertEqual(self.vm.summary, "shortcuts_summary|assigned=2|count=10")

    def test_a_modifier_alone_keeps_capturing(self):
        self.vm.begin_capture(self.key("DeNoise"))
        self.vm.handle_key(0x11, ctrl=True, alt=False, shift=False, win=False)
        self.assertTrue(self.vm.capturing)

    def test_escape_cancels_and_backspace_clears(self):
        key = self.key("DeNoise")
        self.vm.assign(key, "F13")
        self.vm.begin_capture(key)
        self.vm.handle_key(0x1B, ctrl=False, alt=False, shift=False, win=False)
        self.assertFalse(self.vm.capturing)
        self.assertEqual(self.row("DeNoise")["shortcut"], "F13")
        self.vm.begin_capture(key)
        self.vm.handle_key(0x08, ctrl=False, alt=False, shift=False, win=False)
        self.assertFalse(self.row("DeNoise")["assigned"])
        self.assertEqual(self.row("DeNoise")["shortcut"], "")

    def test_a_key_that_cannot_be_a_hotkey_is_red_and_not_saved(self):
        self.vm.begin_capture(self.key("DeNoise"))
        self.vm.handle_key(0x09, ctrl=False, alt=False, shift=True, win=False)  # Shift+Tab
        row = self.row("DeNoise")
        self.assertEqual((row["rowState"], row["message"]), ("error", "shortcuts_invalid"))
        self.assertFalse(row["assigned"])
        self.assertFalse(self.vm.save_pending)

    def test_reserved_combinations_are_refused(self):
        self.vm.assign(self.key("DeNoise"), "Ctrl+Q")
        row = self.row("DeNoise")
        self.assertEqual(row["rowState"], "error")
        self.assertEqual(row["message"], "shortcuts_reserved|owner=shortcuts_reserved_quit|shortcut=Ctrl+Q")
        self.assertFalse(row["assigned"])
        self.vm.assign(self.key("DeNoise"), "Ctrl+Space")
        self.assertIn("owner=shortcuts_reserved_palette", self.row("DeNoise")["message"])
        self.assertFalse(self.vm.save_pending)

    def test_a_combination_used_by_another_action_names_it(self):
        self.vm.assign(self.key("Gaussian Blur"), "F13")
        self.vm.flush()
        self.vm.assign(self.key("Cross Dissolve"), "F13")
        row = self.row("Cross Dissolve")
        self.assertEqual(row["message"], "shortcuts_duplicate|name=Gaussian Blur|shortcut=F13")
        self.assertFalse(row["assigned"])
        self.assertFalse(self.vm.save_pending)

    def test_a_premiere_collision_is_saved_with_a_warning(self):
        self.services.premiere = {self.services.parse_shortcut("Ctrl+K"): ("Add Edit", "Razor")}
        self.vm.refresh()
        self.vm.assign(self.key("DeNoise"), "Ctrl+K")
        row = self.row("DeNoise")
        self.assertTrue(row["assigned"])
        self.assertEqual(row["rowState"], "warning")
        self.assertEqual(row["message"], "shortcuts_premiere_conflict|commands=Add Edit, Razor")
        self.assertTrue(self.vm.save_pending)

    def test_a_combination_windows_refuses_shows_on_its_row(self):
        self.vm.assign(self.key("DeNoise"), "F13")
        self.vm.assign(self.key("Cross Dissolve"), "F14")
        self.services.refused_positions = (1,)
        self.vm.flush()
        self.assertEqual(self.row("Cross Dissolve")["rowState"], "error")
        self.assertEqual(self.row("Cross Dissolve")["message"], "shortcuts_register_failed")
        self.assertEqual(self.row("DeNoise")["rowState"], "")

    def test_the_enable_switch_saves(self):
        key = self.key("DeNoise")
        self.vm.assign(key, "F13")
        self.vm.flush()
        self.vm.set_enabled(key, False)
        self.assertFalse(self.row("DeNoise")["shortcutEnabled"])
        self.vm.flush()
        self.assertFalse(self.services.hotkeys[0]["enabled"])

    def test_refresh_keeps_the_search_and_writes_a_pending_save_first(self):
        self.vm.set_query("blur")
        self.vm.assign(self.key("Gaussian Blur"), "F13")
        self.vm.refresh()
        self.assertEqual(self.names(), ["gb", "Gaussian Blur"])
        self.assertEqual(self.row("Gaussian Blur")["shortcut"], "F13")
        self.assertEqual(self.services.calls[0], ("save_hotkey_entries", ["F13"]))

    def test_flush_without_register_only_writes(self):
        self.vm.assign(self.key("DeNoise"), "F13")
        self.vm.flush(register=False)
        self.assertEqual(self.services.calls, [("save_hotkey_entries", ["F13"])])


class AliasesViewModelTests(unittest.TestCase):
    def setUp(self):
        self.services = FakeSettingsServices()
        self.vm = AliasesViewModel(self.services)
        self.saved = []
        self.vm.saved.connect(lambda: self.saved.append(True))

    def rows(self):
        return self.vm.model.rows()

    def row(self, row_id):
        return next(row for row in self.rows() if row["rowId"] == row_id)

    def add(self, alias, target):
        row_id = self.vm.add_alias()
        self.vm.set_alias(row_id, alias)
        self.vm.set_target(row_id, target)
        return row_id

    def test_loads_the_saved_aliases(self):
        self.assertEqual([(r["alias"], r["target"], r["rowState"]) for r in self.rows()],
                         [("gb", "Gaussian Blur", "")])
        self.assertEqual(self.vm.summary, "aliases_summary|count=1")

    def test_a_new_alias_is_saved_after_the_delay(self):
        self.add("cd", "Cross Dissolve")
        self.assertEqual(self.services.calls, [])
        self.assertTrue(self.vm.save_pending)
        self.vm.flush()
        self.assertEqual(self.services.calls,
                         [("save_alias_entries", [("gb", "Gaussian Blur"), ("cd", "Cross Dissolve")])])
        self.assertEqual(self.saved, [True])

    def test_a_blank_new_row_is_not_an_error_and_not_saved(self):
        row_id = self.vm.add_alias()
        self.vm.flush()
        self.assertEqual(self.row(row_id)["rowState"], "")
        self.assertEqual(self.services.calls, [])

    def test_an_incomplete_row_is_marked_and_not_saved(self):
        row_id = self.vm.add_alias()
        self.vm.set_alias(row_id, "x")
        self.vm.flush()
        self.assertEqual((self.row(row_id)["rowState"], self.row(row_id)["message"]), ("error", "aliases_required"))
        self.assertEqual(self.services.calls, [])

    def test_a_duplicate_alias_is_marked(self):
        row_id = self.add("GB", "DeNoise")
        self.vm.flush()
        self.assertEqual(self.row(row_id)["message"], "aliases_duplicate|alias=GB")
        self.assertEqual(self.rows()[0]["rowState"], "")
        self.assertEqual(self.services.calls, [])

    def test_a_cycle_is_marked(self):
        first, second = self.add("aa", "bb"), self.add("bb", "aa")
        self.vm.flush()
        self.assertEqual(self.row(first)["message"], "aliases_cycle")
        self.assertEqual(self.row(second)["message"], "aliases_cycle")

    def test_a_target_the_search_cannot_find_is_a_warning_and_still_saved(self):
        row_id = self.add("zz", "Nothing Here")
        self.vm.flush()
        self.assertEqual((self.row(row_id)["rowState"], self.row(row_id)["message"]),
                         ("warning", "aliases_target_missing|target=Nothing Here"))
        self.assertEqual(self.services.calls,
                         [("save_alias_entries", [("gb", "Gaussian Blur"), ("zz", "Nothing Here")])])

    def test_a_saved_alias_whose_target_is_missing_survives_an_unrelated_edit(self):
        self.services.aliases = [{"alias": "gb", "target": "Gaussian Blur"}, {"alias": "old", "target": "Gone Effect"}]
        self.vm = AliasesViewModel(self.services)
        self.assertEqual(self.rows()[1]["rowState"], "warning")
        self.add("cd", "Cross Dissolve")
        self.vm.flush()
        self.assertEqual(self.services.calls, [("save_alias_entries", [
            ("gb", "Gaussian Blur"), ("old", "Gone Effect"), ("cd", "Cross Dissolve")])])

    def test_an_alias_of_an_alias_is_valid(self):
        self.add("g2", "gb")
        self.vm.flush()
        self.assertEqual(self.services.calls[0][1], [("gb", "Gaussian Blur"), ("g2", "gb")])

    def test_fixing_a_row_saves_it(self):
        row_id = self.vm.add_alias()
        self.vm.set_alias(row_id, "dn")
        self.vm.flush()
        self.assertEqual(self.services.calls, [])
        self.vm.set_target(row_id, "DeNoise")
        self.vm.flush()
        self.assertEqual(self.row(row_id)["rowState"], "")
        self.assertEqual(self.services.calls, [("save_alias_entries", [("gb", "Gaussian Blur"), ("dn", "DeNoise")])])

    def test_removing_saves(self):
        self.vm.remove(self.rows()[0]["rowId"])
        self.vm.flush()
        self.assertEqual(self.services.calls, [("save_alias_entries", [])])
        self.assertEqual(self.vm.summary, "aliases_summary|count=0")

    def test_the_picker_filters_and_picks(self):
        row_id = self.vm.add_alias()
        self.vm.set_alias(row_id, "cd")
        self.vm.open_picker(row_id)
        self.assertTrue(self.vm.pickerOpen)
        self.vm.set_picker_query("dissolve")
        self.assertEqual([t["name"] for t in self.vm.targets.rows()], ["Cross Dissolve"])
        self.vm.set_picker_query("")
        self.vm.set_picker_kind("audio_effects")
        self.assertEqual([t["name"] for t in self.vm.targets.rows()], ["DeNoise"])
        self.vm.pick("Cross Dissolve")
        self.assertFalse(self.vm.pickerOpen)
        self.assertEqual(self.row(row_id)["target"], "Cross Dissolve")
        self.assertEqual(self.services.calls[-1][0], "save_alias_entries")

    def test_opening_the_picker_resets_its_filter(self):
        self.vm.open_picker(self.rows()[0]["rowId"])
        self.vm.set_picker_kind("presets")
        self.vm.close_picker()
        self.vm.open_picker(self.rows()[0]["rowId"])
        self.assertEqual(self.vm.kindIndex, 0)
        self.assertEqual(len(self.vm.targets.rows()), 4)

    def test_edits_and_problems_reach_the_list_view(self):
        changed = []
        self.vm.model.dataChanged.connect(lambda first, _last, _roles=(): changed.append(first.row()))
        row_id = self.vm.add_alias()
        self.vm.set_alias(row_id, "x")
        self.vm.flush()
        self.assertEqual(changed.count(1), 2)  # the typed alias, then the "required" note

    def test_an_invalid_row_survives_a_targets_refresh(self):
        row_id = self.add("x", "")
        self.vm.flush()
        self.vm.refresh_targets()
        self.assertEqual(self.row(row_id)["message"], "aliases_required")


class DiagnosticsViewModelTests(unittest.TestCase):
    def setUp(self):
        self.services = FakeSettingsServices()
        self.vm = DiagnosticsViewModel(self.services)

    def row(self, key):
        return next(row for row in self.vm.model.rows() if row["key"] == key)

    def test_rows_summary_and_action_labels(self):
        self.assertEqual(self.vm.summary, "diag_summary_attention|count=2")
        self.assertEqual(self.row("catalog")["actionLabel"], "diag_action_refresh_catalog")
        self.assertEqual(self.row("premiere")["actionLabel"], "")
        self.assertEqual(self.vm.version, "diag_version|version=0.54.0")

    def test_all_healthy_says_so(self):
        for check in self.services.checks:
            check["healthy"] = True
        self.vm.refresh()
        self.assertEqual(self.vm.summary, "diag_summary_ok")

    def test_an_action_runs_through_the_services(self):
        self.vm.run_action("catalog")
        self.assertEqual(self.services.calls, [("run_diagnostic_action", "refresh_catalog")])

    def test_edit_shortcuts_asks_for_the_shortcuts_section(self):
        asked = []
        self.vm.sectionRequested.connect(asked.append)
        self.vm.run_action("global_shortcuts")
        self.assertEqual(asked, ["shortcuts"])
        self.assertEqual(self.services.calls, [])

    def test_an_actions_result_shows_on_its_row(self):
        self.vm.run_action("preset_catalog")
        self.assertEqual(self.row("preset_catalog")["note"], "diag_import_done")

    def test_reload_catalogs_says_what_happened(self):
        self.vm.reload_catalogs()
        self.assertEqual(self.vm.status, "diag_reload_requested")
        self.services.plugin_connected = False
        self.vm.reload_catalogs()
        self.assertEqual(self.vm.status, "diag_reload_offline")

    def test_the_log_is_offered_only_in_the_dev_build(self):
        self.assertFalse(self.vm.devBuild)
        self.services.log = r"C:\x\fxpalette.log"
        self.vm.refresh()
        self.assertTrue(self.vm.devBuild)
        self.assertEqual(self.vm.logPath, r"C:\x\fxpalette.log")
        self.vm.open_log()
        self.assertEqual(self.services.calls[-1], ("open_log",))


if __name__ == "__main__":
    unittest.main()
