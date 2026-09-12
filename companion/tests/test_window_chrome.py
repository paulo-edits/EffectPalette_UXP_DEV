"""window_chrome: the hit-test geometry is pure and tested here; the Win32 glue is host-tested."""

from __future__ import annotations

import unittest

import window_chrome as chrome

METRICS = chrome.ChromeMetrics(title_height=40, button_width=46)
W, H = 1000, 600


def hit(x, y, *, maximized=False, dpr=1.0, width=W, height=H):
    return chrome.hit_test(x, y, width, height, dpr=dpr, maximized=maximized, metrics=METRICS)


class HitTestTests(unittest.TestCase):
    def test_edges_and_corners_resize(self):
        cases = {
            (2, 300): chrome.HTLEFT, (W - 3, 300): chrome.HTRIGHT,
            (500, 2): chrome.HTTOP, (500, H - 3): chrome.HTBOTTOM,
            (2, 2): chrome.HTTOPLEFT, (W - 3, 2): chrome.HTTOPRIGHT,
            (2, H - 3): chrome.HTBOTTOMLEFT, (W - 3, H - 3): chrome.HTBOTTOMRIGHT,
        }
        for (x, y), expected in cases.items():
            self.assertEqual(hit(x, y), expected, (x, y))

    def test_the_free_title_bar_is_the_caption(self):
        self.assertEqual(hit(60, 20), chrome.HTCAPTION)
        self.assertEqual(hit(500, 20), chrome.HTCAPTION)

    def test_the_maximise_button_is_the_native_maximise_button(self):
        # Buttons, right-aligned: minimise, maximise, close, 46 px each.
        self.assertEqual(hit(W - 46 - 23, 20), chrome.HTMAXBUTTON)

    def test_minimise_and_close_are_left_to_qml(self):
        self.assertEqual(hit(W - 23, 20), chrome.HTCLIENT)
        self.assertEqual(hit(W - 2 * 46 - 23, 20), chrome.HTCLIENT)

    def test_the_content_is_client(self):
        self.assertEqual(hit(500, 300), chrome.HTCLIENT)
        self.assertEqual(hit(500, 40), chrome.HTCLIENT)  # first row below the bar

    def test_maximised_has_no_resize_edges(self):
        self.assertEqual(hit(2, 300, maximized=True), chrome.HTCLIENT)
        self.assertEqual(hit(500, 2, maximized=True), chrome.HTCAPTION)

    def test_geometry_scales_with_the_display(self):
        # At 150 % the 40 px bar is 60 physical px and each button 69.
        width = 1500
        self.assertEqual(hit(750, 50, dpr=1.5, width=width), chrome.HTCAPTION)
        self.assertEqual(hit(750, 70, dpr=1.5, width=width), chrome.HTCLIENT)
        self.assertEqual(hit(width - 69 - 30, 30, dpr=1.5, width=width), chrome.HTMAXBUTTON)


class WindowChromeTests(unittest.TestCase):
    def test_attach_is_harmless_where_there_is_no_real_window(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtGui, QtWidgets
        # A full QApplication, like every other suite: a bare QGuiApplication created here
        # would break later tests that need widgets.
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        window = QtGui.QWindow()
        window.resize(400, 300)
        window.show()
        bound = chrome.WindowChrome(window, METRICS)
        self.assertIsInstance(bound.attach(), bool)
        bound.detach()
        self.assertFalse(bound.attached)
        window.close()
        del app


if __name__ == "__main__":
    unittest.main()
