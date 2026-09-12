"""Our own title bar on a real Windows window.

The window stays a normal WS_OVERLAPPEDWINDOW, so the taskbar button, resizing, Aero snap,
the Windows 11 snap-layouts flyout, the DWM shadow and the rounded corners all stay native.
A native event filter makes the whole window client area and answers Windows' hit-test
questions from the title-bar geometry QML owns. Verified in a spike on 2026-09-12 (see
docs/superpowers/specs/2026-09-12-app-window-design.md); only hit_test() is unit-tested here,
the Win32 glue is host-tested.
"""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

from PySide6 import QtCore

HTCLIENT, HTCAPTION, HTMAXBUTTON = 1, 2, 9
HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = range(10, 18)

WM_NCCALCSIZE, WM_NCHITTEST = 0x0083, 0x0084
WM_NCMOUSEMOVE, WM_NCLBUTTONDOWN, WM_NCLBUTTONUP, WM_NCMOUSELEAVE = 0x00A0, 0x00A1, 0x00A2, 0x02A2
SM_CXFRAME, SM_CXPADDEDBORDER = 32, 92
DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND = 20, 33, 2
SWP_FRAMECHANGED_ONLY = 0x0027  # NOSIZE | NOMOVE | NOZORDER | FRAMECHANGED


@dataclass(frozen=True)
class ChromeMetrics:
    title_height: int       # logical px
    button_width: int       # logical px; minimise, maximise, close, right-aligned in that order
    resize_border: int = 8  # physical px


def hit_test(x: float, y: float, width: float, height: float, *, dpr: float, maximized: bool,
             metrics: ChromeMetrics) -> int:
    """What (x, y) is, in physical px from the client area's top-left corner.

    width/height are the client area's physical size. Normal windows are all client area, so
    this is also window-relative; maximised, the client is inset by the off-screen frame and
    there are no resize edges.
    """
    if not maximized:
        border = metrics.resize_border
        left, right = x < border, x >= width - border
        top, bottom = y < border, y >= height - border
        if top and left:
            return HTTOPLEFT
        if top and right:
            return HTTOPRIGHT
        if bottom and left:
            return HTBOTTOMLEFT
        if bottom and right:
            return HTBOTTOMRIGHT
        if left:
            return HTLEFT
        if right:
            return HTRIGHT
        if top:
            return HTTOP
        if bottom:
            return HTBOTTOM
    lx, ly, logical_width = x / dpr, y / dpr, width / dpr
    if 0 <= ly < metrics.title_height:
        max_left = logical_width - 2 * metrics.button_width
        if max_left <= lx < max_left + metrics.button_width:
            return HTMAXBUTTON
        if lx >= logical_width - 3 * metrics.button_width:
            return HTCLIENT  # minimise and close: QML handles those clicks
        return HTCAPTION
    return HTCLIENT


class WindowChrome(QtCore.QAbstractNativeEventFilter):
    """Binds one QWindow. attach() after the window's first show(); a no-op off Windows."""

    def __init__(self, window, metrics: ChromeMetrics):
        super().__init__()
        self._window = window
        self._metrics = metrics
        self._hwnd = 0
        self._user32 = None

    @property
    def attached(self) -> bool:
        return bool(self._hwnd)

    def attach(self) -> bool:
        if sys.platform != "win32" or self._hwnd:
            return bool(self._hwnd)
        from ctypes import wintypes
        try:
            self._user32 = ctypes.WinDLL("user32")
            dwmapi = ctypes.WinDLL("dwmapi")
        except OSError:
            return False
        app = QtCore.QCoreApplication.instance()
        if app is None:
            return False
        app.installNativeEventFilter(self)
        self._hwnd = int(self._window.winId())
        hwnd = wintypes.HWND(self._hwnd)

        def dwm_set(attribute: int, value: int) -> None:
            data = ctypes.c_int(value)
            dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data))

        class MARGINS(ctypes.Structure):
            _fields_ = [("left", ctypes.c_int), ("right", ctypes.c_int),
                        ("top", ctypes.c_int), ("bottom", ctypes.c_int)]

        dwm_set(DWMWA_USE_IMMERSIVE_DARK_MODE, 1)  # dark system menu and snap flyouts
        dwm_set(DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
        dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(0, 0, 1, 0)))  # shadow
        size = self._window.size()
        self._user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_FRAMECHANGED_ONLY)
        self._window.resize(size)  # Qt reserved room for a frame that no longer exists
        return True

    def detach(self) -> None:
        app = QtCore.QCoreApplication.instance()
        if app is not None and self._hwnd:
            app.removeNativeEventFilter(self)
        self._hwnd = 0

    def _maximized(self) -> bool:
        from ctypes import wintypes
        return bool(self._user32.IsZoomed(wintypes.HWND(self._hwnd)))

    def nativeEventFilter(self, event_type, message):
        if not self._hwnd or bytes(event_type) != b"windows_generic_MSG":
            return False, 0
        from ctypes import wintypes
        msg = wintypes.MSG.from_address(int(message))
        if msg.hWnd != self._hwnd:
            return False, 0
        if msg.message == WM_NCCALCSIZE and msg.wParam:
            if self._maximized():
                self._inset_maximized_client(msg.lParam)
            return True, 0
        if msg.message == WM_NCHITTEST:
            return True, self._hit(ctypes.c_short(msg.lParam & 0xFFFF).value,
                                   ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value)
        if msg.message == WM_NCMOUSEMOVE:
            self._window.setProperty("maxButtonHovered", msg.wParam == HTMAXBUTTON)
        elif msg.message == WM_NCMOUSELEAVE:
            self._window.setProperty("maxButtonHovered", False)
        elif msg.message == WM_NCLBUTTONDOWN and msg.wParam == HTMAXBUTTON:
            return True, 0
        elif msg.message == WM_NCLBUTTONUP and msg.wParam == HTMAXBUTTON:
            if self._maximized():
                self._window.showNormal()
            else:
                self._window.showMaximized()
            return True, 0
        return False, 0

    def _inset_maximized_client(self, lparam: int) -> None:
        from ctypes import wintypes

        class NCCALCSIZE_PARAMS(ctypes.Structure):
            _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]

        params = NCCALCSIZE_PARAMS.from_address(lparam)
        dpi = self._user32.GetDpiForWindow(wintypes.HWND(self._hwnd))
        frame = (self._user32.GetSystemMetricsForDpi(SM_CXFRAME, dpi)
                 + self._user32.GetSystemMetricsForDpi(SM_CXPADDEDBORDER, dpi))
        rect = params.rgrc[0]
        rect.left += frame
        rect.right -= frame
        rect.top += frame
        rect.bottom -= frame

    def _hit(self, screen_x: int, screen_y: int) -> int:
        from ctypes import wintypes
        origin = wintypes.POINT(0, 0)
        self._user32.ClientToScreen(wintypes.HWND(self._hwnd), ctypes.byref(origin))
        client = wintypes.RECT()
        self._user32.GetClientRect(wintypes.HWND(self._hwnd), ctypes.byref(client))
        return hit_test(screen_x - origin.x, screen_y - origin.y, client.right, client.bottom,
                        dpr=self._window.devicePixelRatio(), maximized=self._maximized(),
                        metrics=self._metrics)
