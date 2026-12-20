# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
"""Win32 DPI awareness and logical sizing for the Tk desktop."""

import ctypes
from ctypes import wintypes
import sys


_native = False


def enable_dpi_awareness():
    global _native
    if sys.platform != "win32":
        return
    user = ctypes.WinDLL("user32", use_last_error=True)
    try:
        configure = user.SetProcessDpiAwarenessContext
        configure.argtypes = [ctypes.c_void_p]
        configure.restype = wintypes.BOOL
        if not configure(ctypes.c_void_p(-4)):
            # A host manifest can lock the process default; set the Tk thread before it creates a window.
            configure_thread = user.SetThreadDpiAwarenessContext
            configure_thread.argtypes = [ctypes.c_void_p]
            configure_thread.restype = ctypes.c_void_p
            configure_thread(ctypes.c_void_p(-4))
    except AttributeError:
        user.SetProcessDPIAware()
    _native = True


def window_dpi(window):
    if not _native:
        return 96
    try:
        dpi = ctypes.windll.user32.GetDpiForWindow
        dpi.argtypes = [wintypes.HWND]
        dpi.restype = wintypes.UINT
        return dpi(window.winfo_id()) or 96
    except AttributeError:
        return round(float(window.tk.call("tk", "scaling")) * 72)


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


def work_area(window):
    if _native:
        user = ctypes.windll.user32
        monitor_for = user.MonitorFromWindow
        monitor_for.argtypes = [wintypes.HWND, wintypes.DWORD]
        monitor_for.restype = wintypes.HANDLE
        monitor_info = user.GetMonitorInfoW
        monitor_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
        info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
        if monitor_info(monitor_for(window.winfo_id(), 2), ctypes.byref(info)):
            return info.work.right - info.work.left, info.work.bottom - info.work.top
    return window.winfo_screenwidth(), window.winfo_screenheight()


class Display:
    def __init__(self, root):
        self.root = root
        self.dpi = 0
        self.refresh()

    def refresh(self):
        dpi = window_dpi(self.root)
        if dpi == self.dpi:
            return False
        self.dpi = dpi
        if _native:
            self.root.tk.call("tk", "scaling", dpi / 72)
        return True

    def px(self, value):
        return round(value * self.dpi / 96)

    def size(self, win, width, height, minimum=None, *, resize=True):
        area_width, area_height = work_area(self.root)
        limit_width = max(1, area_width - self.px(28))
        limit_height = max(1, area_height - self.px(64))
        def fit(w, h):
            return min(self.px(w), limit_width), min(self.px(h), limit_height)
        if minimum:
            win.minsize(*fit(*minimum))
        if resize:
            w, h = fit(width, height)
            win.geometry(f"{w}x{h}")
