"""Windows-only visual helpers for transparent top-level windows.

On Windows 11, DWM still draws a thin rounded outline around frameless
layered tool windows even when Qt's translucent background attributes are
set.  Pixel Paws asks DWM to omit the corners and border so the desktop pet,
speech bubble and statistics card stay visually background-free.  Other
platforms (and older Windows builds without these attributes) simply keep
their default frame because every failure is ignored.
"""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtWidgets import QWidget

# DWM window attributes from dwmapi.h (Windows 11).
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWA_BORDER_COLOR = 34
_DWMWCP_DONOTROUND = 1
_DWMWA_COLOR_NONE = 0xFFFFFFFE


def clear_native_window_frame(widget: QWidget) -> None:
    """Remove any DWM border and rounded corners from *widget* (best effort)."""
    if sys.platform != "win32":
        return
    try:
        from ctypes import wintypes

        dwmapi = ctypes.windll.dwmapi
        set_attribute = dwmapi.DwmSetWindowAttribute
        set_attribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        set_attribute.restype = ctypes.c_long

        hwnd = wintypes.HWND(int(widget.winId()))
        corner = ctypes.c_uint(_DWMWCP_DONOTROUND)
        set_attribute(
            hwnd,
            _DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(corner),
            ctypes.sizeof(corner),
        )
        border = ctypes.c_uint(_DWMWA_COLOR_NONE)
        set_attribute(
            hwnd,
            _DWMWA_BORDER_COLOR,
            ctypes.byref(border),
            ctypes.sizeof(border),
        )
    except Exception:  # pragma: no cover - defensive for non-Windows/older DWM
        pass
