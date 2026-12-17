"""Pure Python 3.13 stdlib system-tray app, keyboard hook, and Win32 OSD."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import math
import os
import subprocess
import sys
import threading
import winreg

from py.keybindings import (
    DEFAULT_KEY_VOLUME_DOWN,
    DEFAULT_KEY_VOLUME_MUTE,
    DEFAULT_KEY_VOLUME_UP,
    MOD_ALT,
    MOD_CTRL,
    MOD_NONE,
    MOD_SHIFT,
    normalize_binding,
    parse_binding,
)
from py.media_info import MediaInfoProvider, ro_initialize_mta, ro_uninitialize
from py.wasapi import MusicVolumeController, co_initialize, co_uninitialize


# ---------------------------------------------------------------------------
# 64-bit safe Win32 types
# ---------------------------------------------------------------------------
LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
DWORD_PTR = ctypes.c_size_t

HWND = wintypes.HWND
HINSTANCE = wintypes.HINSTANCE
HMODULE = wintypes.HMODULE
HICON = wintypes.HICON
HBITMAP = wintypes.HBITMAP
HBRUSH = wintypes.HBRUSH
HFONT = wintypes.HFONT
HPEN = wintypes.HPEN
HRGN = wintypes.HRGN
HMENU = wintypes.HMENU
HDC = wintypes.HDC
HANDLE = wintypes.HANDLE
ATOM = wintypes.ATOM
UINT = wintypes.UINT
DWORD = wintypes.DWORD
WORD = wintypes.WORD
BYTE = wintypes.BYTE
BOOL = wintypes.BOOL
INT = ctypes.c_int
LONG = ctypes.c_long
LPCWSTR = wintypes.LPCWSTR
LPVOID = ctypes.c_void_p
COLORREF = wintypes.COLORREF

WNDPROC = ctypes.WINFUNCTYPE(LRESULT, HWND, UINT, WPARAM, LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, INT, WPARAM, LPARAM)


# ---------------------------------------------------------------------------
# Win32 Structures
# ---------------------------------------------------------------------------
class POINT(ctypes.Structure):
    _fields_ = [("x", LONG), ("y", LONG)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", LONG),
        ("top", LONG),
        ("right", LONG),
        ("bottom", LONG),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", HWND),
        ("message", UINT),
        ("wParam", WPARAM),
        ("lParam", LPARAM),
        ("time", DWORD),
        ("pt", POINT),
    ]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", UINT),
        ("style", UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", INT),
        ("cbWndExtra", INT),
        ("hInstance", HINSTANCE),
        ("hIcon", HICON),
        ("hCursor", HANDLE),
        ("hbrBackground", HBRUSH),
        ("lpszMenuName", LPCWSTR),
        ("lpszClassName", LPCWSTR),
        ("hIconSm", HICON),
    ]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", DWORD),
        ("scanCode", DWORD),
        ("flags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", DWORD),
        ("Data2", WORD),
        ("Data3", WORD),
        ("Data4", BYTE * 8),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", DWORD),
        ("hWnd", HWND),
        ("uID", UINT),
        ("uFlags", UINT),
        ("uCallbackMessage", UINT),
        ("hIcon", HICON),
        ("szTip", ctypes.c_wchar * 128),
        ("dwState", DWORD),
        ("dwStateMask", DWORD),
        ("szInfo", ctypes.c_wchar * 256),
        ("uTimeoutOrVersion", UINT),
        ("szInfoTitle", ctypes.c_wchar * 64),
        ("dwInfoFlags", DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", HICON),
    ]


class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", BOOL),
        ("xHotspot", DWORD),
        ("yHotspot", DWORD),
        ("hbmMask", HBITMAP),
        ("hbmColor", HBITMAP),
    ]


class BITMAPV5HEADER(ctypes.Structure):
    _fields_ = [
        ("bV5Size", DWORD),
        ("bV5Width", LONG),
        ("bV5Height", LONG),
        ("bV5Planes", WORD),
        ("bV5BitCount", WORD),
        ("bV5Compression", DWORD),
        ("bV5SizeImage", DWORD),
        ("bV5XPelsPerMeter", LONG),
        ("bV5YPelsPerMeter", LONG),
        ("bV5ClrUsed", DWORD),
        ("bV5ClrImportant", DWORD),
        ("bV5RedMask", DWORD),
        ("bV5GreenMask", DWORD),
        ("bV5BlueMask", DWORD),
        ("bV5AlphaMask", DWORD),
        ("bV5CSType", DWORD),
        ("bV5Endpoints", BYTE * 36),
        ("bV5GammaRed", DWORD),
        ("bV5GammaGreen", DWORD),
        ("bV5GammaBlue", DWORD),
        ("bV5Intent", DWORD),
        ("bV5ProfileData", DWORD),
        ("bV5ProfileSize", DWORD),
        ("bV5Reserved", DWORD),
    ]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", HDC),
        ("fErase", BOOL),
        ("rcPaint", RECT),
        ("fRestore", BOOL),
        ("fIncUpdate", BOOL),
        ("rgbReserved", BYTE * 32),
    ]


# ---------------------------------------------------------------------------
# Win32 Constants
# ---------------------------------------------------------------------------
ERROR_ALREADY_EXISTS = 183

WH_KEYBOARD_LL = 13
WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_PAINT = 0x000F
WM_CLOSE = 0x0010
WM_ENDSESSION = 0x0016
WM_ERASEBKGND = 0x0014
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_TIMER = 0x0113
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_APP = 0x8000

WM_APP_TRAY = WM_APP + 1
WM_APP_SHOW_OSD = WM_APP + 2
WM_APP_RELOAD_CONFIG = WM_APP + 3
WM_APP_SET_CAPTURE_MODE = WM_APP + 4

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF

KEYEVENTF_KEYUP = 0x0002
REINJECT_EXTRA_INFO = 0x564D4301

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

MF_STRING = 0x00000000
MF_GRAYED = 0x00000001
MF_UNCHECKED = 0x00000000
MF_CHECKED = 0x00000008
MF_SEPARATOR = 0x00000800

TPM_RIGHTBUTTON = 0x0002
TPM_NONOTIFY = 0x0080
TPM_RETURNCMD = 0x0100

WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

LWA_ALPHA = 0x00000002
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
HWND_TOPMOST = HWND(-1)
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010

SPI_GETWORKAREA = 0x0030

BI_BITFIELDS = 3
DIB_RGB_COLORS = 0

TRANSPARENT = 1
CLEARTYPE_QUALITY = 5
DEFAULT_CHARSET = 1
FW_NORMAL = 400
FW_SEMIBOLD = 600
FW_BOLD = 700
PS_SOLID = 0
NULL_PEN = 8
SRCCOPY = 0x00CC0020

DT_LEFT = 0x00000000
DT_RIGHT = 0x00000002
DT_VCENTER = 0x00000004
DT_SINGLELINE = 0x00000020
DT_NOPREFIX = 0x00000800
DT_END_ELLIPSIS = 0x00008000

OSD_WIDTH = 304
OSD_HEIGHT = 76
OSD_TIMER_ID = 1
OSD_HIDE_MS = 1200

MUTEX_NAME = "Local\\VolumeMusicControl_Py_SingleInstance"
RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "VolumeMusicControl"

CMD_TOGGLE_ENABLED = 1001
CMD_TOGGLE_OSD = 1002
CMD_TOGGLE_MUTE = 1003
CMD_TOGGLE_STARTUP = 1004
CMD_OPEN_SETTINGS = 1005
CMD_OPEN_CONFIG = 1006
CMD_RELOAD_CONFIG = 1007
CMD_EXIT = 1008


# ---------------------------------------------------------------------------
# Win32 DLL Bindings (explicit 64-bit argtypes & restype on ALL functions)
# ---------------------------------------------------------------------------
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

# kernel32
kernel32.CreateMutexW.argtypes = [LPVOID, BOOL, LPCWSTR]
kernel32.CreateMutexW.restype = HANDLE

kernel32.CloseHandle.argtypes = [HANDLE]
kernel32.CloseHandle.restype = BOOL

kernel32.GetModuleHandleW.argtypes = [LPCWSTR]
kernel32.GetModuleHandleW.restype = HMODULE

kernel32.GetCurrentProcess.argtypes = []
kernel32.GetCurrentProcess.restype = HANDLE

kernel32.SetProcessWorkingSetSize.argtypes = [HANDLE, ctypes.c_size_t, ctypes.c_size_t]
kernel32.SetProcessWorkingSetSize.restype = BOOL

# user32
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = ATOM

user32.UnregisterClassW.argtypes = [LPCWSTR, HINSTANCE]
user32.UnregisterClassW.restype = BOOL

user32.CreateWindowExW.argtypes = [
    DWORD, LPCWSTR, LPCWSTR, DWORD,
    INT, INT, INT, INT,
    HWND, HMENU, HINSTANCE, LPVOID,
]
user32.CreateWindowExW.restype = HWND

user32.DestroyWindow.argtypes = [HWND]
user32.DestroyWindow.restype = BOOL

user32.DefWindowProcW.argtypes = [HWND, UINT, WPARAM, LPARAM]
user32.DefWindowProcW.restype = LRESULT

user32.RegisterWindowMessageW.argtypes = [LPCWSTR]
user32.RegisterWindowMessageW.restype = UINT

user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), HWND, UINT, UINT]
user32.GetMessageW.restype = BOOL

user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.TranslateMessage.restype = BOOL

user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.restype = LRESULT

user32.PostMessageW.argtypes = [HWND, UINT, WPARAM, LPARAM]
user32.PostMessageW.restype = BOOL

user32.PostQuitMessage.argtypes = [INT]
user32.PostQuitMessage.restype = None

user32.SetTimer.argtypes = [HWND, ctypes.c_size_t, UINT, LPVOID]
user32.SetTimer.restype = ctypes.c_size_t

user32.KillTimer.argtypes = [HWND, ctypes.c_size_t]
user32.KillTimer.restype = BOOL

user32.ShowWindow.argtypes = [HWND, INT]
user32.ShowWindow.restype = BOOL

user32.SetWindowPos.argtypes = [HWND, HWND, INT, INT, INT, INT, UINT]
user32.SetWindowPos.restype = BOOL

user32.InvalidateRect.argtypes = [HWND, ctypes.POINTER(RECT), BOOL]
user32.InvalidateRect.restype = BOOL

user32.BeginPaint.argtypes = [HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.BeginPaint.restype = HDC

user32.EndPaint.argtypes = [HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.EndPaint.restype = BOOL

user32.FillRect.argtypes = [HDC, ctypes.POINTER(RECT), HBRUSH]
user32.FillRect.restype = INT

user32.DrawTextW.argtypes = [HDC, LPCWSTR, INT, ctypes.POINTER(RECT), UINT]
user32.DrawTextW.restype = INT

user32.SetWindowRgn.argtypes = [HWND, HRGN, BOOL]
user32.SetWindowRgn.restype = INT

user32.SetLayeredWindowAttributes.argtypes = [HWND, COLORREF, BYTE, DWORD]
user32.SetLayeredWindowAttributes.restype = BOOL

user32.SystemParametersInfoW.argtypes = [UINT, UINT, LPVOID, UINT]
user32.SystemParametersInfoW.restype = BOOL

user32.SetForegroundWindow.argtypes = [HWND]
user32.SetForegroundWindow.restype = BOOL

user32.CreatePopupMenu.argtypes = []
user32.CreatePopupMenu.restype = HMENU

user32.AppendMenuW.argtypes = [HMENU, UINT, ctypes.c_size_t, LPCWSTR]
user32.AppendMenuW.restype = BOOL

user32.TrackPopupMenu.argtypes = [HMENU, UINT, INT, INT, INT, HWND, LPVOID]
user32.TrackPopupMenu.restype = BOOL

user32.DestroyMenu.argtypes = [HMENU]
user32.DestroyMenu.restype = BOOL

user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.GetCursorPos.restype = BOOL

user32.SetWindowsHookExW.argtypes = [INT, HOOKPROC, HINSTANCE, DWORD]
user32.SetWindowsHookExW.restype = HANDLE

user32.UnhookWindowsHookEx.argtypes = [HANDLE]
user32.UnhookWindowsHookEx.restype = BOOL

user32.CallNextHookEx.argtypes = [HANDLE, INT, WPARAM, LPARAM]
user32.CallNextHookEx.restype = LRESULT

user32.GetAsyncKeyState.argtypes = [INT]
user32.GetAsyncKeyState.restype = ctypes.c_short

user32.keybd_event.argtypes = [BYTE, BYTE, DWORD, ULONG_PTR]
user32.keybd_event.restype = None

user32.CreateIconIndirect.argtypes = [ctypes.POINTER(ICONINFO)]
user32.CreateIconIndirect.restype = HICON

user32.DestroyIcon.argtypes = [HICON]
user32.DestroyIcon.restype = BOOL

user32.GetDC.argtypes = [HWND]
user32.GetDC.restype = HDC

user32.ReleaseDC.argtypes = [HWND, HDC]
user32.ReleaseDC.restype = INT

# shell32
shell32.Shell_NotifyIconW.argtypes = [DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = BOOL

# gdi32
gdi32.CreateDIBSection.argtypes = [
    HDC, LPVOID, UINT, ctypes.POINTER(LPVOID), HANDLE, DWORD
]
gdi32.CreateDIBSection.restype = HBITMAP

gdi32.CreateBitmap.argtypes = [INT, INT, UINT, UINT, LPVOID]
gdi32.CreateBitmap.restype = HBITMAP

gdi32.CreateCompatibleDC.argtypes = [HDC]
gdi32.CreateCompatibleDC.restype = HDC

gdi32.DeleteDC.argtypes = [HDC]
gdi32.DeleteDC.restype = BOOL

gdi32.CreateCompatibleBitmap.argtypes = [HDC, INT, INT]
gdi32.CreateCompatibleBitmap.restype = HBITMAP

gdi32.BitBlt.argtypes = [HDC, INT, INT, INT, INT, HDC, INT, INT, DWORD]
gdi32.BitBlt.restype = BOOL

gdi32.CreateRoundRectRgn.argtypes = [INT, INT, INT, INT, INT, INT]
gdi32.CreateRoundRectRgn.restype = HRGN

gdi32.CreateSolidBrush.argtypes = [COLORREF]
gdi32.CreateSolidBrush.restype = HBRUSH

gdi32.CreatePen.argtypes = [INT, INT, COLORREF]
gdi32.CreatePen.restype = HPEN

gdi32.CreateFontW.argtypes = [
    INT, INT, INT, INT, INT,
    DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD,
    LPCWSTR,
]
gdi32.CreateFontW.restype = HFONT

gdi32.SelectObject.argtypes = [HDC, HANDLE]
gdi32.SelectObject.restype = HANDLE

gdi32.DeleteObject.argtypes = [HANDLE]
gdi32.DeleteObject.restype = BOOL

gdi32.GetStockObject.argtypes = [INT]
gdi32.GetStockObject.restype = HANDLE

gdi32.SetBkMode.argtypes = [HDC, INT]
gdi32.SetBkMode.restype = INT

gdi32.SetTextColor.argtypes = [HDC, COLORREF]
gdi32.SetTextColor.restype = COLORREF

gdi32.RoundRect.argtypes = [HDC, INT, INT, INT, INT, INT, INT]
gdi32.RoundRect.restype = BOOL

gdi32.Polygon.argtypes = [HDC, ctypes.POINTER(POINT), INT]
gdi32.Polygon.restype = BOOL

gdi32.MoveToEx.argtypes = [HDC, INT, INT, ctypes.POINTER(POINT)]
gdi32.MoveToEx.restype = BOOL

gdi32.LineTo.argtypes = [HDC, INT, INT]
gdi32.LineTo.restype = BOOL


# ---------------------------------------------------------------------------
# Helpers & Config
# ---------------------------------------------------------------------------
def rgb(r: int, g: int, b: int) -> int:
    """Convert RGB bytes to Win32 COLORREF (0x00BBGGRR)."""
    return (b << 16) | (g << 8) | r


DEFAULT_TARGET_PROCESSES = [
    "spotify",
    "youtube music",
    "youtube-music-desktop-app",
    "youtubemusic",
    "ytmdesktop",
    "youtube music desktop app",
    "pear-desktop",
]

DEFAULT_BROWSER_PROCESSES = [
    "chrome",
    "msedge",
    "brave",
    "opera",
    "vivaldi",
    "firefox",
    "zen",
]

DEFAULT_BROWSER_KEYWORDS = [
    "youtube music",
    "spotify",
]


def _normalize_modifier(value: object) -> str:
    if not isinstance(value, str):
        return "Shift"
    trimmed = value.strip().lower()
    if trimmed == "shift":
        return "Shift"
    if trimmed == "alt":
        return "Alt"
    if trimmed in ("ctrl", "control"):
        return "Ctrl"
    if trimmed == "none":
        return "None"
    return "Shift"


def _modifier_to_bit(modifier: str) -> int:
    mod = modifier.lower()
    if mod == "shift":
        return MOD_SHIFT
    if mod == "alt":
        return MOD_ALT
    if mod in ("ctrl", "control"):
        return MOD_CTRL
    return MOD_NONE


def _clean_str_list(value: object, fallback: list[str]) -> list[str]:
    if not isinstance(value, list):
        return list(fallback)
    cleaned = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    return cleaned if cleaned else list(fallback)


def default_config() -> dict:
    """Return a fresh normalized default config dict matching config.json schema."""
    return {
        "StepPercent": 2,
        "InterceptMute": True,
        "FallbackToSystemVolume": False,
        "ShowOsd": True,
        "ShowTrackInOsd": True,
        "PassthroughModifier": "Shift",
        "KeyVolumeUp": DEFAULT_KEY_VOLUME_UP,
        "KeyVolumeDown": DEFAULT_KEY_VOLUME_DOWN,
        "KeyVolumeMute": DEFAULT_KEY_VOLUME_MUTE,
        "TargetProcesses": list(DEFAULT_TARGET_PROCESSES),
        "MatchBrowserByWindowTitle": True,
        "BrowserProcesses": list(DEFAULT_BROWSER_PROCESSES),
        "BrowserWindowTitleKeywords": list(DEFAULT_BROWSER_KEYWORDS),
    }


def normalize_config(raw: object) -> dict:
    """Normalize loaded JSON data into a complete config dict."""
    cfg = default_config()
    if not isinstance(raw, dict):
        return cfg

    step = raw.get("StepPercent", 2)
    if isinstance(step, bool) or not isinstance(step, (int, float)):
        step = 2
    step_int = int(step)
    cfg["StepPercent"] = 2 if step_int < 1 else min(step_int, 100)

    cfg["InterceptMute"] = bool(raw.get("InterceptMute", True))
    cfg["FallbackToSystemVolume"] = bool(raw.get("FallbackToSystemVolume", False))
    cfg["ShowOsd"] = bool(raw.get("ShowOsd", True))
    cfg["ShowTrackInOsd"] = bool(raw.get("ShowTrackInOsd", True))
    cfg["PassthroughModifier"] = _normalize_modifier(raw.get("PassthroughModifier", "Shift"))
    cfg["KeyVolumeUp"] = normalize_binding(
        raw.get("KeyVolumeUp", DEFAULT_KEY_VOLUME_UP), VK_VOLUME_UP
    )
    cfg["KeyVolumeDown"] = normalize_binding(
        raw.get("KeyVolumeDown", DEFAULT_KEY_VOLUME_DOWN), VK_VOLUME_DOWN
    )
    cfg["KeyVolumeMute"] = normalize_binding(
        raw.get("KeyVolumeMute", DEFAULT_KEY_VOLUME_MUTE), VK_VOLUME_MUTE
    )
    cfg["TargetProcesses"] = _clean_str_list(raw.get("TargetProcesses"), DEFAULT_TARGET_PROCESSES)
    cfg["MatchBrowserByWindowTitle"] = bool(raw.get("MatchBrowserByWindowTitle", True))
    cfg["BrowserProcesses"] = _clean_str_list(raw.get("BrowserProcesses"), DEFAULT_BROWSER_PROCESSES)
    cfg["BrowserWindowTitleKeywords"] = _clean_str_list(
        raw.get("BrowserWindowTitleKeywords"), DEFAULT_BROWSER_KEYWORDS
    )
    return cfg


def load_config(path: str) -> dict:
    """Load config.json from disk, creating defaults if missing or invalid."""
    if not os.path.isfile(path):
        cfg = default_config()
        save_config_safe(path, cfg)
        return cfg
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
        return normalize_config(data)
    except Exception:
        cfg = default_config()
        save_config_safe(path, cfg)
        return cfg


def save_config_safe(path: str, cfg: dict) -> None:
    """Write normalized config.json safely without raising on I/O failure."""
    try:
        normalized = normalize_config(cfg)
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(normalized, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Programmatic 32x32 Anti-Aliased Speaker/Music HICON
# ---------------------------------------------------------------------------
def _point_in_poly(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-9) + xi):
            inside = not inside
        j = i
    return inside


def _dist_to_arc(px: float, py: float, cx: float, cy: float, radius: float, max_ang_deg: float) -> float:
    dx = px - cx
    dy = py - cy
    dist = math.hypot(dx, dy)
    angle_deg = math.degrees(math.atan2(dy, dx))
    if abs(angle_deg) <= max_ang_deg:
        return abs(dist - radius)
    rad = math.radians(max_ang_deg)
    ex = cx + radius * math.cos(rad)
    ey1 = cy + radius * math.sin(rad)
    ey2 = cy - radius * math.sin(rad)
    return min(math.hypot(px - ex, py - ey1), math.hypot(px - ex, py - ey2))


def create_speaker_hicon() -> HICON:
    """Generate a crisp 32x32 green/teal speaker/music HICON via CreateDIBSection + CreateIconIndirect."""
    size = 32
    speaker_poly = [
        (6.5, 12.2),
        (10.5, 12.2),
        (15.5, 7.6),
        (15.5, 24.4),
        (10.5, 19.8),
        (6.5, 19.8),
    ]

    bmi = BITMAPV5HEADER()
    bmi.bV5Size = ctypes.sizeof(BITMAPV5HEADER)
    bmi.bV5Width = size
    bmi.bV5Height = -size  # top-down DIB
    bmi.bV5Planes = 1
    bmi.bV5BitCount = 32
    bmi.bV5Compression = BI_BITFIELDS
    bmi.bV5RedMask = 0x00FF0000
    bmi.bV5GreenMask = 0x0000FF00
    bmi.bV5BlueMask = 0x000000FF
    bmi.bV5AlphaMask = 0xFF000000
    bmi.bV5CSType = 0x73524742  # LCS_sRGB
    bmi.bV5Intent = 4

    bits_ptr = LPVOID()
    screen_dc = user32.GetDC(None)
    hbm_color = None
    hbm_mask = None
    try:
        hbm_color = gdi32.CreateDIBSection(
            screen_dc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits_ptr), None, 0
        )
        if not hbm_color or not bits_ptr.value:
            raise OSError("CreateDIBSection failed")

        pixels = (ctypes.c_uint32 * (size * size)).from_address(bits_ptr.value)
        sub_offsets = (0.25, 0.75)

        for y in range(size):
            for x in range(size):
                acc_r = 0.0
                acc_g = 0.0
                acc_b = 0.0
                acc_a = 0.0

                for sy in sub_offsets:
                    for sx in sub_offsets:
                        px = x + sx
                        py = y + sy
                        dist_c = math.hypot(px - 15.5, py - 15.5)

                        if dist_c > 15.0:
                            continue

                        # Circular dark badge + subtle ring border
                        if dist_c > 13.6:
                            r, g, b, a = 66, 74, 90, 255
                        else:
                            r, g, b, a = 22, 25, 32, 255

                        # Vibrant emerald/teal speaker + soundwaves
                        in_speaker = _point_in_poly(px, py, speaker_poly)
                        d_wave1 = _dist_to_arc(px, py, 14.5, 16.0, 5.2, 50.0)
                        d_wave2 = _dist_to_arc(px, py, 14.5, 16.0, 9.2, 54.0)

                        if in_speaker:
                            r, g, b = 30, 215, 96
                        elif d_wave1 <= 1.15:
                            r, g, b = 30, 215, 96
                        elif d_wave2 <= 1.15:
                            r, g, b = 20, 198, 138

                        acc_r += r
                        acc_g += g
                        acc_b += b
                        acc_a += a

                a_int = int(round(acc_a * 0.25))
                if a_int == 0:
                    pixels[y * size + x] = 0
                else:
                    r_int = int(round(acc_r * 0.25))
                    g_int = int(round(acc_g * 0.25))
                    b_int = int(round(acc_b * 0.25))
                    pixels[y * size + x] = (a_int << 24) | (r_int << 16) | (g_int << 8) | b_int

        zero_mask = (BYTE * (size * 4))()
        hbm_mask = gdi32.CreateBitmap(size, size, 1, 1, zero_mask)
        if not hbm_mask:
            raise OSError("CreateBitmap failed")

        icon_info = ICONINFO()
        icon_info.fIcon = True
        icon_info.xHotspot = 0
        icon_info.yHotspot = 0
        icon_info.hbmMask = hbm_mask
        icon_info.hbmColor = hbm_color

        hicon = user32.CreateIconIndirect(ctypes.byref(icon_info))
        if not hicon:
            raise OSError("CreateIconIndirect failed")
        return hicon
    finally:
        if hbm_mask:
            gdi32.DeleteObject(hbm_mask)
        if hbm_color:
            gdi32.DeleteObject(hbm_color)
        if screen_dc:
            user32.ReleaseDC(None, screen_dc)


# ---------------------------------------------------------------------------
# Main Tray Application
# ---------------------------------------------------------------------------
class TrayApplication:
    """Manages keyboard hook, STA audio worker, tray icon/menu, and native OSD."""

    def __init__(self, workspace_dir: str) -> None:
        self._workspace_dir = workspace_dir
        self._launcher_path = os.path.join(workspace_dir, "volume_music_control.pyw")
        self._config_path = os.path.join(workspace_dir, "config.json")
        self._config: dict = {}
        self._bind_up: tuple[int, int] = (VK_VOLUME_UP, MOD_NONE)
        self._bind_down: tuple[int, int] = (VK_VOLUME_DOWN, MOD_NONE)
        self._bind_mute: tuple[int, int] = (VK_VOLUME_MUTE, MOD_NONE)
        self._intercept_mute: bool = True
        self._passthrough_bit: int = MOD_SHIFT
        self._apply_config(load_config(self._config_path))

        self._controller = MusicVolumeController()
        self._enabled = True
        self._capture_paused = False
        self._stopping = False
        self._menu_open = False

        self._lock = threading.Lock()
        self._pending_steps = 0
        self._pending_mute = False
        self._worker_event = threading.Event()

        self._osd_lock = threading.Lock()
        self._osd_title = "Müzik"
        self._osd_percent = 0
        self._osd_muted = False
        self._osd_track = ""
        self._osd_timer_active = False

        self._swallowed_vks: set[int] = set()
        self._hook_handle: HANDLE | None = None
        self._hicon: HICON | None = None
        self._tray_hwnd: HWND | None = None
        self._osd_hwnd: HWND | None = None
        self._tray_added = False
        self._wm_taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")

        self._hinstance = kernel32.GetModuleHandleW(None)
        self._tray_class_name = "VolumeMusicControl_PyTrayWnd"
        self._osd_class_name = "VolumeMusicControl_PyOsdWnd"

        # Keep WINFUNCTYPE callbacks on self so GC never collects them
        self._tray_wndproc = WNDPROC(self._on_tray_wndproc)
        self._osd_wndproc = WNDPROC(self._on_osd_wndproc)
        self._hook_proc = HOOKPROC(self._ll_keyboard_proc)

        # Cached GDI objects for OSD painting (freed on shutdown)
        self._font_title = gdi32.CreateFontW(
            -13, 0, 0, 0, FW_NORMAL, 0, 0, 0,
            DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI"
        )
        self._font_app = gdi32.CreateFontW(
            -11, 0, 0, 0, FW_NORMAL, 0, 0, 0,
            DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI"
        )
        self._font_track = gdi32.CreateFontW(
            -13, 0, 0, 0, FW_SEMIBOLD, 0, 0, 0,
            DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI"
        )
        self._font_percent = gdi32.CreateFontW(
            -13, 0, 0, 0, FW_BOLD, 0, 0, 0,
            DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI"
        )
        self._brush_bg = gdi32.CreateSolidBrush(rgb(22, 23, 28))
        self._brush_track = gdi32.CreateSolidBrush(rgb(54, 57, 68))
        self._brush_fill = gdi32.CreateSolidBrush(rgb(30, 215, 96))
        self._brush_muted = gdi32.CreateSolidBrush(rgb(155, 160, 170))
        self._brush_icon = gdi32.CreateSolidBrush(rgb(235, 240, 245))
        self._brush_icon_muted = gdi32.CreateSolidBrush(rgb(248, 113, 113))
        self._pen_border = gdi32.CreatePen(PS_SOLID, 1, rgb(64, 70, 84))
        self._pen_wave = gdi32.CreatePen(PS_SOLID, 2, rgb(235, 240, 245))
        self._pen_mute_x = gdi32.CreatePen(PS_SOLID, 2, rgb(248, 113, 113))

        self._worker_thread = threading.Thread(
            target=self._worker_loop, name="VolumeWorker", daemon=True
        )

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def run(self) -> None:
        main_com_init = co_initialize()
        try:
            self._hicon = create_speaker_hicon()
            self._create_tray_window()
            self._create_osd_window()
            self._add_or_update_tray_icon(NIM_ADD)
            self._worker_thread.start()
            self._install_keyboard_hook()
            self._trim_working_set()

            msg = MSG()
            while True:
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            self._shutdown()
            co_uninitialize(main_com_init)

    def _trim_working_set(self) -> None:
        try:
            kernel32.SetProcessWorkingSetSize(
                kernel32.GetCurrentProcess(),
                ctypes.c_size_t(-1),
                ctypes.c_size_t(-1),
            )
        except Exception:
            pass

    def _shutdown(self) -> None:
        if self._stopping:
            return
        self._stopping = True

        self._uninstall_keyboard_hook()
        self._worker_event.set()
        if self._worker_thread.is_alive():
            self._worker_thread.join(timeout=0.5)

        if self._tray_added and self._tray_hwnd:
            self._delete_tray_icon()

        if self._osd_hwnd:
            if self._osd_timer_active:
                user32.KillTimer(self._osd_hwnd, OSD_TIMER_ID)
                self._osd_timer_active = False
            user32.DestroyWindow(self._osd_hwnd)
            self._osd_hwnd = None

        if self._tray_hwnd:
            user32.DestroyWindow(self._tray_hwnd)
            self._tray_hwnd = None

        user32.UnregisterClassW(self._osd_class_name, self._hinstance)
        user32.UnregisterClassW(self._tray_class_name, self._hinstance)

        if self._hicon:
            user32.DestroyIcon(self._hicon)
            self._hicon = None

        for gdi_obj in (
            self._font_title,
            self._font_app,
            self._font_track,
            self._font_percent,
            self._brush_bg,
            self._brush_track,
            self._brush_fill,
            self._brush_muted,
            self._brush_icon,
            self._brush_icon_muted,
            self._pen_border,
            self._pen_wave,
            self._pen_mute_x,
        ):
            if gdi_obj:
                gdi32.DeleteObject(gdi_obj)

    # ------------------------------------------------------------------
    # Windows & Tray Icon
    # ------------------------------------------------------------------
    def _create_tray_window(self) -> None:
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._tray_wndproc
        wc.hInstance = self._hinstance
        wc.lpszClassName = self._tray_class_name
        user32.RegisterClassExW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(
            0,
            self._tray_class_name,
            "VolumeMusicControlTray",
            0,
            0, 0, 0, 0,
            None, None, self._hinstance, None,
        )
        if not hwnd:
            raise OSError("CreateWindowExW failed for tray window")
        self._tray_hwnd = hwnd

    def _create_osd_window(self) -> None:
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._osd_wndproc
        wc.hInstance = self._hinstance
        wc.lpszClassName = self._osd_class_name
        user32.RegisterClassExW(ctypes.byref(wc))

        ex_style = (
            WS_EX_TOPMOST
            | WS_EX_TOOLWINDOW
            | WS_EX_NOACTIVATE
            | WS_EX_TRANSPARENT
            | WS_EX_LAYERED
        )
        x, y = self._compute_osd_position()
        hwnd = user32.CreateWindowExW(
            ex_style,
            self._osd_class_name,
            "VolumeMusicControlOSD",
            WS_POPUP,
            x, y, OSD_WIDTH, OSD_HEIGHT,
            None, None, self._hinstance, None,
        )
        if not hwnd:
            raise OSError("CreateWindowExW failed for OSD window")

        user32.SetLayeredWindowAttributes(hwnd, 0, 235, LWA_ALPHA)
        hrgn = gdi32.CreateRoundRectRgn(0, 0, OSD_WIDTH, OSD_HEIGHT, 16, 16)
        if hrgn:
            if not user32.SetWindowRgn(hwnd, hrgn, True):
                gdi32.DeleteObject(hrgn)

        self._osd_hwnd = hwnd

    def _compute_osd_position(self) -> tuple[int, int]:
        wa = RECT()
        if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(wa), 0):
            x = wa.left + ((wa.right - wa.left) - OSD_WIDTH) // 2
            y = wa.bottom - OSD_HEIGHT - 28
            return x, y
        return 400, 400

    def _build_nid(self) -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._tray_hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_APP_TRAY
        nid.hIcon = self._hicon
        nid.szTip = (
            "VolumeMusicControl (Aktif)"
            if self._enabled
            else "VolumeMusicControl (Devre Dışı)"
        )
        return nid

    def _add_or_update_tray_icon(self, message: int) -> None:
        if not self._tray_hwnd or not self._hicon:
            return
        nid = self._build_nid()
        if shell32.Shell_NotifyIconW(message, ctypes.byref(nid)):
            if message == NIM_ADD:
                self._tray_added = True

    def _delete_tray_icon(self) -> None:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._tray_hwnd
        nid.uID = 1
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        self._tray_added = False

    def _on_tray_wndproc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if self._wm_taskbar_created and msg == self._wm_taskbar_created:
            self._add_or_update_tray_icon(NIM_ADD)
            return 0

        if msg == WM_APP_TRAY:
            event_id = lparam & 0xFFFF
            if event_id in (WM_RBUTTONUP, WM_LBUTTONUP):
                self._show_context_menu()
            return 0

        if msg == WM_APP_SHOW_OSD:
            self._show_osd_from_payload()
            return 0

        if msg == WM_APP_RELOAD_CONFIG:
            self._apply_config(load_config(self._config_path))
            self._add_or_update_tray_icon(NIM_MODIFY)
            return 0

        if msg == WM_APP_SET_CAPTURE_MODE:
            self._capture_paused = wparam != 0
            if self._capture_paused:
                self._swallowed_vks.clear()
            return 0

        if msg in (WM_CLOSE, WM_ENDSESSION):
            self._shutdown()
            user32.PostQuitMessage(0)
            return 0

        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0

        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    # ------------------------------------------------------------------
    # Tray Context Menu (Turkish, zero background timers)
    # ------------------------------------------------------------------
    def _build_status_text(self) -> str:
        try:
            sessions = self._controller.get_matched_sessions(self._config)
            if not sessions:
                return "Aktif müzik uygulaması yok"

            grouped: dict[str, dict] = {}
            ordered_labels: list[str] = []
            for sess in sessions:
                if not isinstance(sess, dict):
                    continue
                label = (sess.get("matched_label") or sess.get("process_name") or "Müzik").strip()
                if not label:
                    label = "Müzik"
                key = label.lower()
                if key not in grouped:
                    grouped[key] = (label, sess)
                    ordered_labels.append(key)
                elif sess.get("is_active") and not grouped[key][1].get("is_active"):
                    grouped[key] = (label, sess)

            if not ordered_labels:
                return "Aktif müzik uygulaması yok"

            parts: list[str] = []
            for key in ordered_labels:
                label, sess = grouped[key]
                pct = int(round(float(sess.get("volume", 0.0)) * 100.0))
                entry = f"{label} (%{pct})"
                if sess.get("is_muted"):
                    entry += " (Sessiz)"
                parts.append(entry)

            return "Hedef: " + " | ".join(parts)
        except Exception:
            return "Aktif müzik uygulaması yok"

    @staticmethod
    def _format_modifier_hint(modifier: str) -> str:
        if modifier.lower() == "none":
            return "Sistem Sesi Kısayolu: Kapalı"
        label = modifier if modifier else "Shift"
        return f"{label} + Ses / Mute = Sistem Sesi"

    def _expected_startup_command(self) -> str:
        pythonw_path = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        return f'"{pythonw_path}" "{self._launcher_path}"'

    def _is_startup_enabled(self) -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
                value, _ = winreg.QueryValueEx(key, RUN_VALUE_NAME)
                if not isinstance(value, str):
                    return False
                return value.strip().lower() == self._expected_startup_command().lower()
        except OSError:
            return False

    def _set_startup_enabled(self, enable: bool) -> None:
        try:
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
            ) as key:
                if enable:
                    winreg.SetValueEx(
                        key, RUN_VALUE_NAME, 0, winreg.REG_SZ, self._expected_startup_command()
                    )
                else:
                    try:
                        winreg.DeleteValue(key, RUN_VALUE_NAME)
                    except FileNotFoundError:
                        pass
        except OSError:
            pass

    def _show_context_menu(self) -> None:
        if self._menu_open or not self._tray_hwnd:
            return
        self._menu_open = True
        hmenu = None
        try:
            cfg = self._config
            status_text = self._build_status_text()
            startup_checked = self._is_startup_enabled()
            hint_text = self._format_modifier_hint(cfg.get("PassthroughModifier", "Shift"))

            hmenu = user32.CreatePopupMenu()
            if not hmenu:
                return

            user32.AppendMenuW(hmenu, MF_STRING | MF_GRAYED, 0, status_text)
            user32.AppendMenuW(
                hmenu,
                MF_STRING | (MF_CHECKED if self._enabled else MF_UNCHECKED),
                CMD_TOGGLE_ENABLED,
                "Aktif (Ses Tuşlarını Yakala)",
            )
            user32.AppendMenuW(
                hmenu,
                MF_STRING | (MF_CHECKED if cfg.get("ShowOsd", True) else MF_UNCHECKED),
                CMD_TOGGLE_OSD,
                "Ses Göstergesi (OSD)",
            )
            user32.AppendMenuW(
                hmenu,
                MF_STRING | (MF_CHECKED if cfg.get("InterceptMute", True) else MF_UNCHECKED),
                CMD_TOGGLE_MUTE,
                "Sessize Alma Tuşunu da Yakala",
            )
            user32.AppendMenuW(
                hmenu,
                MF_STRING | (MF_CHECKED if startup_checked else MF_UNCHECKED),
                CMD_TOGGLE_STARTUP,
                "Windows ile Başlat",
            )
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(hmenu, MF_STRING | MF_GRAYED, 0, hint_text)
            user32.AppendMenuW(
                hmenu, MF_STRING, CMD_OPEN_SETTINGS, "Ayarlar ve Tuş Atamaları..."
            )
            user32.AppendMenuW(
                hmenu, MF_STRING, CMD_OPEN_CONFIG, "Ayarları Aç (config.json)"
            )
            user32.AppendMenuW(
                hmenu, MF_STRING, CMD_RELOAD_CONFIG, "Ayarları Yenile"
            )
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(hmenu, MF_STRING, CMD_EXIT, "Çıkış")

            pt = POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(self._tray_hwnd)
            cmd = user32.TrackPopupMenu(
                hmenu,
                TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_NONOTIFY,
                pt.x,
                pt.y,
                0,
                self._tray_hwnd,
                None,
            )
            user32.PostMessageW(self._tray_hwnd, WM_NULL, 0, 0)
        finally:
            if hmenu:
                user32.DestroyMenu(hmenu)
            self._menu_open = False

        self._handle_menu_command(cmd)

    def _apply_config(self, cfg: dict) -> None:
        """Store normalized config and pre-parse hook keybindings for zero-alloc hook checks."""
        self._config = cfg
        self._bind_up = parse_binding(cfg.get("KeyVolumeUp", DEFAULT_KEY_VOLUME_UP), VK_VOLUME_UP)
        self._bind_down = parse_binding(
            cfg.get("KeyVolumeDown", DEFAULT_KEY_VOLUME_DOWN), VK_VOLUME_DOWN
        )
        self._bind_mute = parse_binding(
            cfg.get("KeyVolumeMute", DEFAULT_KEY_VOLUME_MUTE), VK_VOLUME_MUTE
        )
        self._intercept_mute = bool(cfg.get("InterceptMute", True))
        self._passthrough_bit = _modifier_to_bit(cfg.get("PassthroughModifier", "Shift"))

    def _open_settings_ui(self) -> None:
        if not os.path.isfile(self._config_path):
            save_config_safe(self._config_path, self._config)
        pythonw_path = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if not os.path.isfile(pythonw_path):
            pythonw_path = sys.executable
        try:
            subprocess.Popen(
                [pythonw_path, "-m", "py.settings_ui", self._config_path, str(self._tray_hwnd)],
                cwd=self._workspace_dir,
            )
        except Exception:
            pass

    def _handle_menu_command(self, cmd: int) -> None:
        if cmd == CMD_TOGGLE_ENABLED:
            self._enabled = not self._enabled
            self._add_or_update_tray_icon(NIM_MODIFY)
        elif cmd == CMD_TOGGLE_OSD:
            updated = dict(self._config)
            updated["ShowOsd"] = not bool(updated.get("ShowOsd", True))
            self._apply_config(normalize_config(updated))
            save_config_safe(self._config_path, self._config)
        elif cmd == CMD_TOGGLE_MUTE:
            updated = dict(self._config)
            updated["InterceptMute"] = not bool(updated.get("InterceptMute", True))
            self._apply_config(normalize_config(updated))
            save_config_safe(self._config_path, self._config)
        elif cmd == CMD_TOGGLE_STARTUP:
            self._set_startup_enabled(not self._is_startup_enabled())
        elif cmd == CMD_OPEN_SETTINGS:
            self._open_settings_ui()
        elif cmd == CMD_OPEN_CONFIG:
            if not os.path.isfile(self._config_path):
                save_config_safe(self._config_path, self._config)
            try:
                subprocess.Popen(["notepad.exe", self._config_path])
            except Exception:
                pass
        elif cmd == CMD_RELOAD_CONFIG:
            self._apply_config(load_config(self._config_path))
            self._add_or_update_tray_icon(NIM_MODIFY)
        elif cmd == CMD_EXIT:
            self._shutdown()
            user32.PostQuitMessage(0)

    # ------------------------------------------------------------------
    # Global Low-Level Keyboard Hook (microsecond, zero COM/I/O)
    # ------------------------------------------------------------------
    def _install_keyboard_hook(self) -> None:
        if self._hook_handle:
            return
        hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc, self._hinstance, 0)
        if not hook:
            raise OSError(f"SetWindowsHookExW failed: {ctypes.get_last_error()}")
        self._hook_handle = hook

    def _uninstall_keyboard_hook(self) -> None:
        if self._hook_handle:
            user32.UnhookWindowsHookEx(self._hook_handle)
            self._hook_handle = None

    def _ll_keyboard_proc(self, ncode: int, wparam: int, lparam: int) -> int:
        try:
            if ncode < 0 or self._stopping or self._capture_paused or not self._enabled:
                return user32.CallNextHookEx(self._hook_handle, ncode, wparam, lparam)

            kb = KBDLLHOOKSTRUCT.from_address(lparam)
            if (kb.dwExtraInfo & 0xFFFFFFFF) == REINJECT_EXTRA_INFO:
                return user32.CallNextHookEx(self._hook_handle, ncode, wparam, lparam)

            vk = kb.vkCode

            if wparam in (WM_KEYUP, WM_SYSKEYUP):
                if vk in self._swallowed_vks:
                    self._swallowed_vks.discard(vk)
                    return 1
                return user32.CallNextHookEx(self._hook_handle, ncode, wparam, lparam)

            if wparam not in (WM_KEYDOWN, WM_SYSKEYDOWN):
                return user32.CallNextHookEx(self._hook_handle, ncode, wparam, lparam)

            up_vk, up_mods = self._bind_up
            down_vk, down_mods = self._bind_down
            mute_vk, mute_mods = self._bind_mute

            if vk != up_vk and vk != down_vk and (not self._intercept_mute or vk != mute_vk):
                return user32.CallNextHookEx(self._hook_handle, ncode, wparam, lparam)

            cur_mods = MOD_NONE
            if user32.GetAsyncKeyState(VK_CONTROL) & 0x8000:
                cur_mods |= MOD_CTRL
            if user32.GetAsyncKeyState(VK_MENU) & 0x8000:
                cur_mods |= MOD_ALT
            if user32.GetAsyncKeyState(VK_SHIFT) & 0x8000:
                cur_mods |= MOD_SHIFT

            action = 0  # 1 = up, -1 = down, 2 = mute
            req_mods = MOD_NONE
            best_spec = -1

            if vk == up_vk and (cur_mods & up_mods) == up_mods:
                spec = up_mods.bit_count()
                if spec > best_spec:
                    best_spec = spec
                    action = 1
                    req_mods = up_mods
            if vk == down_vk and (cur_mods & down_mods) == down_mods:
                spec = down_mods.bit_count()
                if spec > best_spec:
                    best_spec = spec
                    action = -1
                    req_mods = down_mods
            if self._intercept_mute and vk == mute_vk and (cur_mods & mute_mods) == mute_mods:
                spec = mute_mods.bit_count()
                if spec > best_spec:
                    best_spec = spec
                    action = 2
                    req_mods = mute_mods

            if action == 0:
                return user32.CallNextHookEx(self._hook_handle, ncode, wparam, lparam)

            passthrough_bit = self._passthrough_bit
            if (
                passthrough_bit != MOD_NONE
                and (req_mods & passthrough_bit) == 0
                and (cur_mods & passthrough_bit) != 0
            ):
                return user32.CallNextHookEx(self._hook_handle, ncode, wparam, lparam)

            self._swallowed_vks.add(vk)
            with self._lock:
                if action == 1:
                    self._pending_steps += 1
                elif action == -1:
                    self._pending_steps -= 1
                else:
                    self._pending_mute = True
            self._worker_event.set()
            return 1
        except Exception:
            return user32.CallNextHookEx(self._hook_handle, ncode, wparam, lparam)

    # ------------------------------------------------------------------
    # Dedicated MTA Worker Thread (0.00% CPU idle, WASAPI + WinRT SMTC)
    # ------------------------------------------------------------------
    @staticmethod
    def _inject_system_key(vk: int) -> None:
        user32.keybd_event(vk, 0, 0, REINJECT_EXTRA_INFO)
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, REINJECT_EXTRA_INFO)

    def _worker_loop(self) -> None:
        ro_init = ro_initialize_mta()
        media_provider: MediaInfoProvider | None = None
        try:
            media_provider = MediaInfoProvider(cache_ttl_seconds=1.5)
            while not self._stopping:
                self._worker_event.wait()
                if self._stopping:
                    break
                self._worker_event.clear()

                with self._lock:
                    steps = self._pending_steps
                    self._pending_steps = 0
                    do_mute = self._pending_mute
                    self._pending_mute = False

                if steps == 0 and not do_mute:
                    continue

                cfg = self._config
                try:
                    if steps != 0:
                        delta = steps * (float(cfg.get("StepPercent", 2)) / 100.0)
                        result = self._controller.adjust_volume(cfg, delta)
                        if result and result.get("found_target"):
                            if cfg.get("ShowOsd", True):
                                pct = int(round(float(result.get("new_volume", 0.0)) * 100.0))
                                track = (
                                    media_provider.get_active_track(cfg)
                                    if cfg.get("ShowTrackInOsd", True)
                                    else ""
                                )
                                self._post_osd(
                                    str(result.get("target_summary") or "Müzik"),
                                    pct,
                                    bool(result.get("is_muted", False)),
                                    track,
                                )
                        elif cfg.get("FallbackToSystemVolume", False):
                            vk = VK_VOLUME_UP if steps > 0 else VK_VOLUME_DOWN
                            for _ in range(abs(steps)):
                                self._inject_system_key(vk)

                    if do_mute:
                        mute_result = self._controller.toggle_mute(cfg)
                        if mute_result and mute_result.get("found_target"):
                            if cfg.get("ShowOsd", True):
                                pct = int(round(float(mute_result.get("new_volume", 0.0)) * 100.0))
                                track = (
                                    media_provider.get_active_track(cfg)
                                    if cfg.get("ShowTrackInOsd", True)
                                    else ""
                                )
                                self._post_osd(
                                    str(mute_result.get("target_summary") or "Müzik"),
                                    pct,
                                    bool(mute_result.get("is_muted", False)),
                                    track,
                                )
                        elif cfg.get("FallbackToSystemVolume", False):
                            self._inject_system_key(VK_VOLUME_MUTE)
                except Exception:
                    # Keep worker thread resilient against transient audio device switches.
                    pass
        finally:
            try:
                if media_provider is not None:
                    media_provider.close()
            finally:
                ro_uninitialize(ro_init)

    def _post_osd(self, title: str, percent: int, is_muted: bool, track: str = "") -> None:
        if self._stopping or not self._tray_hwnd:
            return
        with self._osd_lock:
            self._osd_title = title.strip() or "Müzik"
            self._osd_percent = max(0, min(100, percent))
            self._osd_muted = is_muted
            self._osd_track = track.strip()
        user32.PostMessageW(self._tray_hwnd, WM_APP_SHOW_OSD, 0, 0)

    # ------------------------------------------------------------------
    # Native Win32 OSD Window (zero timers while idle)
    # ------------------------------------------------------------------
    def _show_osd_from_payload(self) -> None:
        if self._stopping or not self._osd_hwnd:
            return
        x, y = self._compute_osd_position()
        user32.SetWindowPos(
            self._osd_hwnd,
            HWND_TOPMOST,
            x, y, OSD_WIDTH, OSD_HEIGHT,
            SWP_NOACTIVATE | SWP_NOSIZE,
        )
        user32.ShowWindow(self._osd_hwnd, SW_SHOWNOACTIVATE)
        user32.InvalidateRect(self._osd_hwnd, None, False)
        user32.SetTimer(self._osd_hwnd, OSD_TIMER_ID, OSD_HIDE_MS, None)
        self._osd_timer_active = True

    def _on_osd_wndproc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_ERASEBKGND:
            return 1

        if msg == WM_TIMER and wparam == OSD_TIMER_ID:
            user32.KillTimer(hwnd, OSD_TIMER_ID)
            self._osd_timer_active = False
            user32.ShowWindow(hwnd, SW_HIDE)
            return 0

        if msg == WM_PAINT:
            self._paint_osd(hwnd)
            return 0

        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _paint_osd(self, hwnd: int) -> None:
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
        if not hdc:
            return

        with self._osd_lock:
            title = self._osd_title
            percent = self._osd_percent
            is_muted = self._osd_muted
            track = self._osd_track

        mem_dc = None
        mem_bmp = None
        old_bmp = None
        try:
            mem_dc = gdi32.CreateCompatibleDC(hdc)
            mem_bmp = gdi32.CreateCompatibleBitmap(hdc, OSD_WIDTH, OSD_HEIGHT)
            old_bmp = gdi32.SelectObject(mem_dc, mem_bmp)

            full_rc = RECT(0, 0, OSD_WIDTH, OSD_HEIGHT)
            user32.FillRect(mem_dc, ctypes.byref(full_rc), self._brush_bg)

            # Subtle rounded pill border
            old_brush = gdi32.SelectObject(mem_dc, self._brush_bg)
            old_pen = gdi32.SelectObject(mem_dc, self._pen_border)
            gdi32.RoundRect(mem_dc, 0, 0, OSD_WIDTH, OSD_HEIGHT, 16, 16)
            gdi32.SelectObject(mem_dc, old_pen)
            gdi32.SelectObject(mem_dc, old_brush)

            # Left speaker glyph (vertically centered)
            self._draw_osd_speaker(mem_dc, 14, 26, is_muted, percent == 0)

            # Title, optional active song, & percentage text
            gdi32.SetBkMode(mem_dc, TRANSPARENT)
            value_text = "Sessiz" if is_muted else f"%{percent}"
            value_color = rgb(248, 113, 113) if is_muted else rgb(255, 255, 255)

            if track:
                # Row 1: Subtle app name (left) + percentage (right)
                old_font = gdi32.SelectObject(mem_dc, self._font_percent)
                gdi32.SetTextColor(mem_dc, value_color)
                value_rc = RECT(OSD_WIDTH - 68, 10, OSD_WIDTH - 14, 26)
                user32.DrawTextW(
                    mem_dc, value_text, -1, ctypes.byref(value_rc),
                    DT_RIGHT | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX,
                )

                gdi32.SelectObject(mem_dc, self._font_app)
                gdi32.SetTextColor(mem_dc, rgb(156, 163, 175))
                title_rc = RECT(46, 10, OSD_WIDTH - 72, 26)
                user32.DrawTextW(
                    mem_dc, title, -1, ctypes.byref(title_rc),
                    DT_LEFT | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS | DT_NOPREFIX,
                )

                # Row 2: Active song title
                gdi32.SelectObject(mem_dc, self._font_track)
                gdi32.SetTextColor(mem_dc, rgb(245, 247, 250))
                track_rc = RECT(46, 27, OSD_WIDTH - 16, 47)
                user32.DrawTextW(
                    mem_dc, track, -1, ctypes.byref(track_rc),
                    DT_LEFT | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS | DT_NOPREFIX,
                )
                gdi32.SelectObject(mem_dc, old_font)

                # Row 3: Progress bar
                bar_left = 46
                bar_top = 56
                bar_right = OSD_WIDTH - 16
                bar_bottom = 63
            else:
                # Clean vertically balanced 2-row layout when no track is active
                old_font = gdi32.SelectObject(mem_dc, self._font_percent)
                gdi32.SetTextColor(mem_dc, value_color)
                value_rc = RECT(OSD_WIDTH - 68, 18, OSD_WIDTH - 14, 38)
                user32.DrawTextW(
                    mem_dc, value_text, -1, ctypes.byref(value_rc),
                    DT_RIGHT | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX,
                )

                gdi32.SelectObject(mem_dc, self._font_title)
                gdi32.SetTextColor(mem_dc, rgb(240, 242, 245))
                title_rc = RECT(46, 18, OSD_WIDTH - 72, 38)
                user32.DrawTextW(
                    mem_dc, title, -1, ctypes.byref(title_rc),
                    DT_LEFT | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS | DT_NOPREFIX,
                )
                gdi32.SelectObject(mem_dc, old_font)

                bar_left = 46
                bar_top = 48
                bar_right = OSD_WIDTH - 16
                bar_bottom = 55

            bar_width = bar_right - bar_left

            null_pen = gdi32.GetStockObject(NULL_PEN)
            old_pen = gdi32.SelectObject(mem_dc, null_pen)
            old_brush = gdi32.SelectObject(mem_dc, self._brush_track)
            gdi32.RoundRect(mem_dc, bar_left, bar_top, bar_right + 1, bar_bottom + 1, 6, 6)

            fill_w = int(round((bar_width * percent) / 100.0))
            if fill_w > 0:
                fill_w = max(6, min(bar_width, fill_w))
                fill_brush = self._brush_muted if is_muted else self._brush_fill
                gdi32.SelectObject(mem_dc, fill_brush)
                gdi32.RoundRect(
                    mem_dc, bar_left, bar_top, bar_left + fill_w + 1, bar_bottom + 1, 6, 6
                )

            gdi32.SelectObject(mem_dc, old_brush)
            gdi32.SelectObject(mem_dc, old_pen)

            gdi32.BitBlt(hdc, 0, 0, OSD_WIDTH, OSD_HEIGHT, mem_dc, 0, 0, SRCCOPY)
        finally:
            if old_bmp and mem_dc:
                gdi32.SelectObject(mem_dc, old_bmp)
            if mem_bmp:
                gdi32.DeleteObject(mem_bmp)
            if mem_dc:
                gdi32.DeleteDC(mem_dc)
            user32.EndPaint(hwnd, ctypes.byref(ps))

    def _draw_osd_speaker(self, hdc: HDC, x: int, y: int, is_muted: bool, is_zero: bool) -> None:
        pts = (POINT * 6)(
            POINT(x + 1, y + 8),
            POINT(x + 5, y + 8),
            POINT(x + 11, y + 3),
            POINT(x + 11, y + 21),
            POINT(x + 5, y + 16),
            POINT(x + 1, y + 16),
        )
        null_pen = gdi32.GetStockObject(NULL_PEN)
        old_pen = gdi32.SelectObject(hdc, null_pen)
        old_brush = gdi32.SelectObject(
            hdc, self._brush_icon_muted if is_muted else self._brush_icon
        )
        gdi32.Polygon(hdc, pts, 6)
        gdi32.SelectObject(hdc, old_brush)

        if is_muted:
            gdi32.SelectObject(hdc, self._pen_mute_x)
            gdi32.MoveToEx(hdc, x + 14, y + 8, None)
            gdi32.LineTo(hdc, x + 20, y + 15)
            gdi32.MoveToEx(hdc, x + 20, y + 8, None)
            gdi32.LineTo(hdc, x + 14, y + 15)
        elif not is_zero:
            gdi32.SelectObject(hdc, self._pen_wave)
            gdi32.MoveToEx(hdc, x + 15, y + 8, None)
            gdi32.LineTo(hdc, x + 16, y + 12)
            gdi32.LineTo(hdc, x + 15, y + 16)
            gdi32.MoveToEx(hdc, x + 18, y + 5, None)
            gdi32.LineTo(hdc, x + 20, y + 12)
            gdi32.LineTo(hdc, x + 18, y + 19)

        gdi32.SelectObject(hdc, old_pen)


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------
def main() -> None:
    """Acquire single-instance mutex and run the tray application."""
    mutex_handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    last_err = ctypes.get_last_error()
    if last_err == ERROR_ALREADY_EXISTS or not mutex_handle:
        if mutex_handle:
            kernel32.CloseHandle(mutex_handle)
        sys.exit(0)

    try:
        workspace_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        app = TrayApplication(workspace_dir)
        app.run()
    finally:
        kernel32.CloseHandle(mutex_handle)


if __name__ == "__main__":
    main()
