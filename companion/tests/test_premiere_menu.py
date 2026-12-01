"""Unit tests for companion/premiere_menu.py (Win32 File > New WM_COMMAND discovery)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import premiere_menu


class PremiereMenuTests(unittest.TestCase):
    def test_clean_menu_item_text_strips_accelerators_shortcuts_and_ellipsis(self):
        self.assertEqual(premiere_menu.clean_menu_item_text("&Adjustment Layer...\tCtrl+Y"), "Adjustment Layer")
        self.assertEqual(premiere_menu.clean_menu_item_text("Bars and Tone..."), "Bars and Tone")
        self.assertEqual(premiere_menu.clean_menu_item_text("P&hotoshop File…"), "Photoshop File")

    def test_localized_names_load_from_fake_premiere_dictionaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pt_dir = root / "Dictionaries" / "pt_BR"
            pt_dir.mkdir(parents=True)
            (pt_dir / "zdictionary_PPRO_pt_BR.dat").write_text(
                '"$$$/MediaCore/Importers/ImporterBarsAndTone/Name=Barras e tom"\n'
                '"$$$/MediaCore/Importers/ImporterColorMatte/Name=Cor fosca"\n'
                '"$$$/Premiere/Menu/MainMenu/File/New/AdjustmentLayer...=&Camada de ajuste..."\n',
                encoding="utf-8",
            )
            premiere_menu.all_localized_names_for_generic_items.cache_clear()
            names = premiere_menu.all_localized_names_for_generic_items(root)
            self.assertIn("barras e tom", names["bars_and_tone"])
            self.assertIn("cor fosca", names["color_matte"])
            self.assertIn("camada de ajuste", names["adjustment_layer"])
            self.assertIn("black video", names["black_video"])

    def test_find_file_new_command_id_matches_localized_hmenu(self):
        class FakeUser32:
            def GetMenu(self, hwnd): return 100
            def GetSubMenu(self, hmenu, pos):
                if hmenu == 100 and pos == 0: return 200
                if hmenu == 200 and pos == 0: return 300
                return 0
            def GetMenuItemCount(self, hmenu): return 3 if hmenu == 300 else 1
            def GetMenuStringW(self, hmenu, pos, buf, maxlen, flags):
                labels = ["&Camada de ajuste...", "Cor fosca...", "Black Video..."]
                buf.value = labels[pos]
                return len(buf.value)
            def GetMenuItemID(self, hmenu, pos): return [11011, 32763, 32764][pos]

        with mock.patch.object(premiere_menu, "_user32", return_value=FakeUser32()):
            cmd_id, label = premiere_menu.find_file_new_command_id(12345, "color_matte")
            self.assertEqual(cmd_id, 32763)
            self.assertEqual(label, "Cor fosca")

            al_id, al_label = premiere_menu.find_file_new_command_id(12345, "adjustment_layer")
            self.assertEqual(al_id, 11011)
            self.assertEqual(al_label, "Camada de ajuste")


if __name__ == "__main__":
    unittest.main()
