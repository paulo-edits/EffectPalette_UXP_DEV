"""Whether Premiere is the foreground application, as the Ctrl+Space hotkey decides it.

It used to read the foreground window's *title* for "Adobe Premiere". Premiere's own
floating panels have an empty title and its dialogs carry their own ("Keyboard Shortcuts"),
so the palette would not open from either; and any other program with that text in a window
title (a browser tab, an editor) was taken for Premiere. The process that owns the window
is what says whose it is.
"""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app


def foreground(*, process, title, hwnd=1234):
    """Patch the Win32 helpers so the foreground window is a given process with a given title."""
    return mock.patch.multiple(
        app,
        foreground_window_handle_native=mock.Mock(return_value=hwnd),
        native_window_process_id=mock.Mock(return_value=42),
        native_process_image_name=mock.Mock(return_value=process),
        foreground_window_title_native=mock.Mock(return_value=title),
    )


class PremiereIsFocusedTests(unittest.TestCase):
    def test_the_main_window_counts(self):
        with foreground(process="Adobe Premiere Pro.exe", title="Adobe Premiere - D:\\p\\x.prproj *"):
            self.assertTrue(app.premiere_is_focused())

    def test_a_floating_panel_with_an_empty_title_counts(self):
        with foreground(process="Adobe Premiere Pro.exe", title=""):
            self.assertTrue(app.premiere_is_focused())

    def test_a_premiere_dialog_counts(self):
        with foreground(process="Adobe Premiere Pro.exe", title="Keyboard Shortcuts"):
            self.assertTrue(app.premiere_is_focused())

    def test_another_program_with_premiere_in_its_title_does_not_count(self):
        with foreground(process="chrome.exe", title="Adobe Premiere Pro shortcuts - Google Chrome"):
            self.assertFalse(app.premiere_is_focused())

    def test_the_palette_itself_does_not_count(self):
        with foreground(process="FX.palette.exe", title="FX.palette"):
            self.assertFalse(app.premiere_is_focused())

    def test_falls_back_to_the_title_when_windows_will_not_name_the_process(self):
        with foreground(process=None, title="Adobe Premiere - x.prproj"):
            self.assertTrue(app.premiere_is_focused())
        with foreground(process=None, title="Notepad"):
            self.assertFalse(app.premiere_is_focused())


if __name__ == "__main__":
    unittest.main()
