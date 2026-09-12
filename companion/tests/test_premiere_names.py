"""Premiere's own display names for shortcut command IDs, against a fake install folder."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from premiere_names import PremiereCommandNames, clean_label, humanize_command_id

MENU = (
    "menu(text:'$$$/Premiere/Menu/MainMenu/Sequence/Snap=&Snap in Timeline', idName:'cmd.sequence.snap');\n"
    "menu(text:'$$$/Premiere/Menu/MainMenu/Clip/Nest=&Nest...', idName:'cmd.clip.nestify');\n"
    "menu(text:'$$$/Premiere/Menu/MainMenu/Captions/Add=Add Caption#{comment}menu note', idName:'cmd.caption.add');\n"
)


class PremiereNamesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.install = Path(self.tmp.name)
        menus = self.install / "Settings" / "EveScripts" / "Menus"
        menus.mkdir(parents=True)
        (menus / "PremierePro_MainMenu.eve").write_text(MENU, encoding="utf-8")
        for locale, snap in (("en_US", "&Snap in Timeline"), ("pt_BR", "&Instantâneo na linha de tempo")):
            folder = self.install / "Dictionaries" / locale
            folder.mkdir(parents=True)
            (folder / f"zdictionary_PPRO_{locale}.dat").write_text(
                f'"$$$/Premiere/Menu/MainMenu/Sequence/Snap={snap}"\n', encoding="utf-8-sig")

    def tearDown(self):
        self.tmp.cleanup()

    def test_menu_commands_use_premieres_own_label(self):
        names = PremiereCommandNames(self.install, "en")
        self.assertEqual(names.name("cmd.sequence.snap"), "Snap in Timeline")
        self.assertEqual(names.name("cmd.clip.nestify"), "Nest")  # no dictionary entry: the menu's default
        self.assertEqual(names.name("cmd.caption.add"), "Add Caption")

    def test_labels_follow_the_language(self):
        names = PremiereCommandNames(self.install, "pt")
        self.assertEqual(names.name("cmd.sequence.snap"), "Instantâneo na linha de tempo")

    def test_commands_in_no_menu_get_a_readable_id(self):
        names = PremiereCommandNames(self.install, "en")
        self.assertEqual(names.name("cmd.multicam.choose.camera.1"), "Multicam › Choose Camera 1")

    def test_no_install_falls_back_to_readable_ids(self):
        self.assertEqual(PremiereCommandNames(None, "en").name("cmd.sequence.snap"), "Sequence › Snap")

    def test_clean_label(self):
        self.assertEqual(clean_label("&Snap in Timeline"), "Snap in Timeline")
        self.assertEqual(clean_label("Add Caption#{comment}menu note"), "Add Caption")
        self.assertEqual(clean_label("Aninhar…"), "Aninhar")
        self.assertEqual(clean_label("Cut && Paste"), "Cut & Paste")

    def test_humanize_command_id(self):
        self.assertEqual(humanize_command_id("cmd.project.zoom.in"), "Project › Zoom In")
        self.assertEqual(humanize_command_id("cmd.export"), "Export")


if __name__ == "__main__":
    unittest.main()
