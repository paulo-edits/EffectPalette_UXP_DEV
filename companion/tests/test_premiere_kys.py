"""Off-host tests for companion/premiere_kys.py and label profile resolution."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app
import premiere_kys


SAMPLE_KYS = """<?xml version="1.0" encoding="utf-8"?>
<PremiereData Version="3">
  <shortcuts Version="1">
    <context.global Version="1">
      <item.1 Version="1">
        <virtualkey>2147483726</virtualkey>
        <modifier.ctrl>true</modifier.ctrl>
        <modifier.alt>false</modifier.alt>
        <modifier.shift>false</modifier.shift>
        <commandname>cmd.clip.nestify</commandname>
      </item.1>
      <item.2 Version="1">
        <commandname>cmd.edit.label.0</commandname>
      </item.2>
      <item.3 Version="1">
        <virtualkey>2147483745</virtualkey>
        <modifier.ctrl>false</modifier.ctrl>
        <modifier.alt>false</modifier.alt>
        <modifier.shift>false</modifier.shift>
        <commandname>cmd.custom.letter</commandname>
      </item.3>
    </context.global>
  </shortcuts>
</PremiereData>
"""


MULTI_MODE_KYS = """<?xml version="1.0" encoding="utf-8"?>
<PremiereData Version="3">
  <shortcuts Version="1">
    <mode.Edit Version="1">
      <context.global Version="1">
        <item.1 Version="1">
          <virtualkey>2147483726</virtualkey>
          <modifier.ctrl>false</modifier.ctrl>
          <modifier.alt>false</modifier.alt>
          <modifier.shift>true</modifier.shift>
          <commandname>cmd.clip.nestify</commandname>
        </item.1>
        <item.2 Version="1">
          <virtualkey>2147483772</virtualkey>
          <modifier.ctrl>true</modifier.ctrl>
          <modifier.alt>true</modifier.alt>
          <modifier.shift>true</modifier.shift>
          <commandname>cmd.edit.label.0</commandname>
        </item.2>
      </context.global>
    </mode.Edit>
    <mode.Color Version="1">
      <context.global Version="1">
        <item.1 Version="1">
          <commandname>cmd.edit.label.0</commandname>
        </item.1>
      </context.global>
    </mode.Color>
  </shortcuts>
</PremiereData>
"""


class PremiereKysTests(unittest.TestCase):
    def test_find_premiere_kys_file_scopes_to_preferred_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kys_26 = root / "26.0" / "Profile-Paulo" / "Win" / "[Custom].kys"
            kys_27 = root / "27.0" / "Profile-Paulo" / "Win" / "[Custom].kys"
            for path in (kys_26, kys_27):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(SAMPLE_KYS, encoding="utf-8")
            # Even if 26.0 has a newer mtime, running Premiere 27.x stays on 27.0.
            os.utime(kys_27, (1000, 1000))
            os.utime(kys_26, (2000, 2000))
            self.assertEqual(premiere_kys.find_premiere_kys_file(root, preferred_version="27.0.0"), kys_27)
            self.assertEqual(premiere_kys.find_premiere_kys_file(root, preferred_version="26.3.2"), kys_26)
            # Backup files are ignored.
            bak = kys_27.with_name("[Custom].kys.fxpalette-20260101-000000.bak")
            bak.write_text(SAMPLE_KYS, encoding="utf-8")
            self.assertEqual(premiere_kys.find_premiere_kys_file(root, preferred_version="27.0.0"), kys_27)

    def test_find_premiere_kys_file_honors_prefs_active_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile = root / "27.0" / "Profile-Paulo"
            active_kys = profile / "Win" / "PauloCustom.kys"
            other_kys = profile / "Win" / "Other.kys"
            active_kys.parent.mkdir(parents=True, exist_ok=True)
            active_kys.write_text(SAMPLE_KYS, encoding="utf-8")
            other_kys.write_text(SAMPLE_KYS, encoding="utf-8")
            os.utime(active_kys, (1000, 1000))
            os.utime(other_kys, (2000, 2000))
            prefs = profile / "Adobe Premiere Pro Prefs"
            prefs.write_text(
                "<PremiereData><FE.Prefs.Shortcuts.Filename>PauloCustom.kys</FE.Prefs.Shortcuts.Filename></PremiereData>",
                encoding="utf-8",
            )
            self.assertEqual(premiere_kys.find_premiere_kys_file(root, preferred_version="27.0.0"), active_kys)

    def test_configure_kys_file_updates_placeholders_and_preserves_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            kys = Path(tmp) / "[Custom].kys"
            kys.write_text(SAMPLE_KYS, encoding="utf-8")

            first = premiere_kys.configure_kys_file(kys)
            self.assertTrue(first["ok"])
            self.assertEqual(first["added"], 18)  # 19 total minus existing cmd.clip.nestify
            self.assertEqual(first["already_bound"], 1)
            self.assertEqual(first["missing"], [])
            self.assertTrue(Path(first["backup"]).exists())

            bindings = premiere_kys.parse_kys_bindings(kys)
            for command in premiere_kys.REQUIRED_PREMIERE_COMMANDS:
                self.assertIn(command, bindings, command)

            # Existing cmd.clip.nestify (Ctrl+N -> 0x4E) is preserved.
            self.assertEqual(bindings["cmd.clip.nestify"], premiere_kys.PremiereCommandShortcut(vk=0x4E, ctrl=True))
            # Lowercase 'a' (97 -> 2147483745) decodes to uppercase VK 0x41.
            self.assertEqual(bindings["cmd.custom.letter"], premiere_kys.PremiereCommandShortcut(vk=0x41))
            # First candidate is uppercase ASCII 'P' (0x50 -> 2147483728), never F13 (0x7C).
            self.assertEqual(bindings["cmd.edit.label.0"].vk, 0x50)

            tree = ET.parse(kys).getroot()
            label0_nodes = [n for n in tree.iter() if (n.findtext("commandname", "") or "").strip() == "cmd.edit.label.0"]
            self.assertEqual(len(label0_nodes), 1)
            self.assertEqual(label0_nodes[0].findtext("virtualkey"), str(0x80000000 + ord("P")))

            # Second run is idempotent and does not write another backup.
            second = premiere_kys.configure_kys_file(kys)
            self.assertEqual(second["added"], 0)
            self.assertEqual(second["already_bound"], 19)
            self.assertEqual(second["backup"], "")

    def test_invalid_f13_codes_are_rejected_and_repaired_across_all_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            kys = Path(tmp) / "[Custom].kys"
            kys.write_text(MULTI_MODE_KYS, encoding="utf-8")

            # Invalid 0x8000007C (2147483772) is treated as unbound so Diagnostics notices it.
            self.assertNotIn("cmd.edit.label.0", premiere_kys.parse_kys_bindings(kys))

            result = premiere_kys.configure_kys_file(kys)
            # 18 unbound commands + cmd.clip.nestify synced into mode.Color
            self.assertEqual(result["added"], 19)

            tree = ET.parse(kys).getroot()
            edit_ctx = tree.find(".//mode.Edit/context.global")
            color_ctx = tree.find(".//mode.Color/context.global")
            for ctx in (edit_ctx, color_ctx):
                bindings_in_ctx = {
                    (n.findtext("commandname", "") or "").strip(): n.findtext("virtualkey", "")
                    for n in ctx
                    if (n.findtext("virtualkey", "") or "").strip()
                }
                for cmd in premiere_kys.REQUIRED_PREMIERE_COMMANDS:
                    self.assertIn(cmd, bindings_in_ctx)
                self.assertEqual(bindings_in_ctx["cmd.edit.label.0"], str(0x80000000 + ord("P")))
                self.assertEqual(bindings_in_ctx["cmd.clip.nestify"], "2147483726")

    def test_find_premiere_command_shortcut_does_not_fall_back_across_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Documents" / "Adobe" / "Premiere Pro"
            old_26 = root / "26.0" / "Profile-Paulo" / "Win" / "[Custom].kys"
            new_27 = root / "27.0" / "Profile-Paulo" / "Win" / "[Custom].kys"
            old_26.parent.mkdir(parents=True, exist_ok=True)
            new_27.parent.mkdir(parents=True, exist_ok=True)
            old_26.write_text(SAMPLE_KYS, encoding="utf-8")
            premiere_kys.configure_kys_file(old_26)
            # 27.0 has a fresh profile with no label bindings, and a newer mtime.
            new_27.write_text(SAMPLE_KYS, encoding="utf-8")
            os.utime(old_26, (1000, 1000))
            os.utime(new_27, (2000, 2000))

            with mock.patch.dict(os.environ, {"USERPROFILE": tmp}):
                shortcut, chosen_file = app.find_premiere_command_shortcut("cmd.edit.label.0")
            self.assertEqual(chosen_file, new_27)
            self.assertIsNone(shortcut)

    def test_label_preferences_load_without_bound_label_shortcut(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Documents" / "Adobe" / "Premiere Pro"
            profile = root / "27.0" / "Profile-Paulo"
            kys = profile / "Win" / "[Custom].kys"
            kys.parent.mkdir(parents=True, exist_ok=True)
            kys.write_text(SAMPLE_KYS, encoding="utf-8")  # cmd.edit.label.0 is unbound
            prefs = profile / "Adobe Premiere Pro Prefs"
            prefs.write_text(
                "<PremiereData>"
                "<BE.Prefs.LabelNames.0>Hook</BE.Prefs.LabelNames.0>"
                "<BE.Prefs.LabelColors.0>255</BE.Prefs.LabelColors.0>"
                "</PremiereData>",
                encoding="utf-8",
            )
            app.invalidate_label_preferences_cache()
            try:
                with mock.patch.dict(os.environ, {"USERPROFILE": tmp}):
                    labels = app.load_premiere_label_preferences()
                self.assertEqual(labels[0]["name"], "Hook")
                self.assertEqual(labels[0]["labelColor"], "#FF0000")
            finally:
                app.invalidate_label_preferences_cache()


if __name__ == "__main__":
    unittest.main()
