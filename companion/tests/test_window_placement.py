"""Where the palette opens relative to the pointer, and the room its result list needs.

The window opens compact (search field and tabs) and grows downward when results appear, so
placing it by its compact height alone left the list running off the bottom of the screen
whenever the pointer was low.
"""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app
from window_control import PaletteWindowController

SCREEN_W, SCREEN_H = 2560, 1440
COMPACT = 90
EXPANDED = 500


def place(pointer_y, *, reserve=0, pointer_x=1200):
    return app.choose_window_position_near_pointer(
        pointer_x=pointer_x,
        pointer_y=pointer_y,
        window_width=760,
        window_height=COMPACT,
        screen_width=SCREEN_W,
        screen_height=SCREEN_H,
        reserve_height=reserve,
    )


class ChooserReserveTests(unittest.TestCase):
    def test_low_pointer_leaves_room_for_the_whole_list(self):
        _x, y = place(pointer_y=1400, reserve=EXPANDED)
        self.assertLessEqual(y + EXPANDED, SCREEN_H - app.POINTER_WINDOW_MARGIN)

    def test_without_a_reserve_the_old_placement_is_unchanged(self):
        # Pointer mid-screen: the search field sits just above it, as before.
        _x, y = place(pointer_y=700)
        self.assertEqual(y, 700 - COMPACT - app.POINTER_VERTICAL_GAP)

    def test_a_high_pointer_keeps_the_search_field_next_to_it(self):
        # The list fits below, so the reserve must not push the field away from the pointer.
        _x, y = place(pointer_y=300, reserve=EXPANDED)
        self.assertEqual(y, 300 - COMPACT - app.POINTER_VERTICAL_GAP)

    def test_a_reserve_taller_than_the_screen_still_returns_a_visible_top(self):
        _x, y = place(pointer_y=700, reserve=SCREEN_H * 2)
        self.assertEqual(y, app.POINTER_WINDOW_MARGIN)


class _Adapter:
    def __init__(self, expanded=None):
        self.moved_to = None
        self._expanded = expanded

    def width(self):
        return 760

    def height_hint(self):
        return COMPACT

    def move(self, x, y):
        self.moved_to = (x, y)

    def has_input_focus(self):
        return True


class _AdapterWithExpanded(_Adapter):
    def expanded_height_hint(self):
        return EXPANDED


class _Scheduler:
    def after(self, *_a, **_k):
        return 1

    def after_cancel(self, *_a, **_k):
        pass


class _Native:
    def foreground_handle(self):
        return None

    def activate_handle(self, _handle):
        pass


class ControllerReserveTests(unittest.TestCase):
    def _anchor(self, adapter):
        seen = {}

        def chooser(**kwargs):
            seen.update(kwargs)
            return 0, 0

        PaletteWindowController(adapter, _Scheduler(), _Native()).anchor_to_pointer(
            pointer=(100, 100), available=(0, 0, SCREEN_W, SCREEN_H), position_chooser=chooser,
        )
        return seen

    def test_passes_the_adapters_expanded_height_to_the_chooser(self):
        self.assertEqual(self._anchor(_AdapterWithExpanded())["reserve_height"], EXPANDED)

    def test_an_adapter_without_one_reserves_nothing(self):
        self.assertEqual(self._anchor(_Adapter())["reserve_height"], 0)


if __name__ == "__main__":
    unittest.main()
