"""Windows 11 native Win32 helpers for non-focus-stealing topmost layered windows,
click-through overlays, system idle detection, clipboard sequence monitoring,
and dark/light theme detection.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import winreg

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Window styles & messages
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

WM_MOUSEACTIVATE = 0x0021
MA_NOACTIVATE = 3

HWND_TOPMOST = ctypes.c_void_p(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040

# Proper 64-bit safe prototypes
if ctypes.sizeof(ctypes.c_void_p) == 8:
    GetWindowLongPtrW = user32.GetWindowLongPtrW
    SetWindowLongPtrW = user32.SetWindowLongPtrW
    LONG_PTR = ctypes.c_longlong
else:
    GetWindowLongPtrW = user32.GetWindowLongW
    SetWindowLongPtrW = user32.SetWindowLongW
    LONG_PTR = ctypes.c_long

GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
GetWindowLongPtrW.restype = LONG_PTR
SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, LONG_PTR]
SetWindowLongPtrW.restype = LONG_PTR

user32.SetWindowPos.argtypes = [
    wt.HWND,
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_uint,
]
user32.SetWindowPos.restype = wt.BOOL

user32.GetClipboardSequenceNumber.argtypes = []
user32.GetClipboardSequenceNumber.restype = wt.DWORD

kernel32.GetTickCount.argtypes = []
kernel32.GetTickCount.restype = wt.DWORD


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT),
        ("dwTime", wt.DWORD),
    ]


user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
user32.GetLastInputInfo.restype = wt.BOOL


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wt.HWND),
        ("message", wt.UINT),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", wt.DWORD),
        ("pt", wt.POINT),
    ]


def apply_pet_window_styles(hwnd: int) -> None:
    """Configure the main pet window as topmost, tool-window, layered, and never-activating."""
    ex = GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    new_ex = ex | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED
    SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new_ex)
    ensure_topmost(hwnd)


def apply_overlay_window_styles(hwnd: int) -> None:
    """Configure the speech-bubble / particles overlay as 100% click-through & non-activating."""
    ex = GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    new_ex = (
        ex
        | WS_EX_TOPMOST
        | WS_EX_TOOLWINDOW
        | WS_EX_NOACTIVATE
        | WS_EX_LAYERED
        | WS_EX_TRANSPARENT
    )
    SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new_ex)
    ensure_topmost(hwnd)


def ensure_topmost(hwnd: int) -> None:
    """Re-assert topmost Z-order (e.g. above Windows 11 taskbar) without activating or stealing focus."""
    if not hwnd:
        return
    user32.SetWindowPos(
        hwnd,
        HWND_TOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
    )


def get_system_idle_seconds() -> float:
    """Return seconds elapsed since the last global mouse/keyboard input on Windows."""
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(lii)):
        return 0.0
    now = kernel32.GetTickCount()
    elapsed_ms = (now - lii.dwTime) & 0xFFFFFFFF
    return elapsed_ms / 1000.0


def get_clipboard_sequence_number() -> int:
    """Lightweight monotonic counter incremented whenever the Windows clipboard changes."""
    return int(user32.GetClipboardSequenceNumber())


def is_windows_dark_mode() -> bool:
    """Query Windows 11 AppsUseLightTheme registry key (True = Dark Mode)."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(val) == 0
    except OSError:
        return True


def handle_no_activate_native_event(message) -> tuple[bool, int]:
    """Intercept WM_MOUSEACTIVATE so clicking or dragging the pet never steals OS focus."""
    try:
        msg = MSG.from_address(int(message))
        if msg.message == WM_MOUSEACTIVATE:
            return True, MA_NOACTIVATE
    except Exception:
        pass
    return False, 0
