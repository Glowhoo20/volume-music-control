"""Pure-stdlib Windows WASAPI per-app audio session volume controller.

Uses only Python 3.13 standard library modules (`ctypes`, `ctypes.wintypes`,
`decimal`, `os`, `uuid`) and signed Windows system DLLs (`ole32.dll`,
`kernel32.dll`, `user32.dll`) so it runs cleanly under Windows Smart App Control.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from decimal import Decimal, ROUND_HALF_UP
import os
import uuid


# ---------------------------------------------------------------------------
# COM & Win32 constants
# ---------------------------------------------------------------------------

S_OK = 0
S_FALSE = 1
RPC_E_CHANGED_MODE = 0x80010106
COINIT_APARTMENTTHREADED = 0x2
CLSCTX_ALL = 0x17
CO_E_NOTINITIALIZED = 0x800401F0

E_DATA_FLOW_RENDER = 0
E_ROLE_CONSOLE = 0
E_ROLE_MULTIMEDIA = 1

AUDIO_SESSION_STATE_INACTIVE = 0
AUDIO_SESSION_STATE_ACTIVE = 1
AUDIO_SESSION_STATE_EXPIRED = 2

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_INSUFFICIENT_BUFFER = 122

_DEFAULT_TARGET_PROCESSES = (
    "spotify",
    "youtube music",
    "youtube-music-desktop-app",
    "youtubemusic",
    "ytmdesktop",
    "youtube music desktop app",
    "pear-desktop",
)

_DEFAULT_BROWSER_PROCESSES = (
    "chrome",
    "msedge",
    "brave",
    "opera",
    "vivaldi",
    "firefox",
    "zen",
)

_DEFAULT_BROWSER_KEYWORDS = (
    "youtube music",
    "spotify",
)


# ---------------------------------------------------------------------------
# GUID structure & IIDs / CLSIDs
# ---------------------------------------------------------------------------

class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, guid_str: str) -> "GUID":
        return cls.from_buffer_copy(uuid.UUID(guid_str).bytes_le)


CLSID_MMDeviceEnumerator = GUID.from_str("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
IID_IMMDeviceEnumerator = GUID.from_str("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
IID_IAudioSessionManager2 = GUID.from_str("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
IID_IAudioSessionControl2 = GUID.from_str("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
IID_ISimpleAudioVolume = GUID.from_str("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")
APP_EVENT_CONTEXT = GUID.from_str("{7E6E4C2B-4B6D-4B1C-9B2E-8A3F5D1E4C9A}")


# ---------------------------------------------------------------------------
# Signed system DLL bindings (64-bit safe explicit .argtypes / .restype)
# ---------------------------------------------------------------------------

_ole32 = ctypes.WinDLL("ole32", use_last_error=False)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32 = ctypes.WinDLL("user32", use_last_error=True)

_ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
_ole32.CoInitializeEx.restype = ctypes.c_long

_ole32.CoUninitialize.argtypes = []
_ole32.CoUninitialize.restype = None

_ole32.CoCreateInstance.argtypes = [
    ctypes.POINTER(GUID),
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(GUID),
    ctypes.POINTER(ctypes.c_void_p),
]
_ole32.CoCreateInstance.restype = ctypes.c_long

_ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
_ole32.CoTaskMemFree.restype = None

_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE

_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
_kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

_user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
_user32.EnumWindows.restype = wintypes.BOOL

_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD

_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsWindowVisible.restype = wintypes.BOOL

_user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
_user32.GetWindowTextLengthW.restype = ctypes.c_int

_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int


# ---------------------------------------------------------------------------
# COM vtable method prototypes (explicit WINFUNCTYPE signatures for 64-bit)
# ---------------------------------------------------------------------------

# IUnknown
_FN_QueryInterface = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)
)
_FN_Release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)

# IMMDeviceEnumerator
_FN_GetDefaultAudioEndpoint = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)
)

# IMMDevice
_FN_Activate = ctypes.WINFUNCTYPE(
    ctypes.c_long,
    ctypes.c_void_p,
    ctypes.POINTER(GUID),
    wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
)
_FN_GetId = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))

# IAudioSessionManager2
_FN_GetSessionEnumerator = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
)

# IAudioSessionEnumerator
_FN_GetCount = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int))
_FN_GetSession = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)
)

# IAudioSessionControl / IAudioSessionControl2
_FN_GetState = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int))
_FN_GetDisplayName = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
)
_FN_GetSessionIdentifier = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
)
_FN_GetProcessId = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)
)
_FN_IsSystemSoundsSession = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)

# ISimpleAudioVolume
_FN_SetMasterVolume = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.c_float, ctypes.POINTER(GUID)
)
_FN_GetMasterVolume = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)
)
_FN_SetMute = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(GUID)
)
_FN_GetMute = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)
)


# ---------------------------------------------------------------------------
# Public COM initialization helpers
# ---------------------------------------------------------------------------

def co_initialize() -> bool:
    """Initialize COM on the current thread (STA).

    Returns True if CoUninitialize should be called on exit (S_OK or S_FALSE),
    or False if COM was already initialized in a different mode (RPC_E_CHANGED_MODE).
    """
    hr = _ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    if hr in (S_OK, S_FALSE):
        return True
    if (hr & 0xFFFFFFFF) == RPC_E_CHANGED_MODE:
        return False
    raise OSError(f"CoInitializeEx failed with HRESULT 0x{hr & 0xFFFFFFFF:08X}")


def co_uninitialize(should_uninit: bool) -> None:
    """Uninitialize COM on the current thread if co_initialize() returned True."""
    if should_uninit:
        _ole32.CoUninitialize()


# ---------------------------------------------------------------------------
# Internal COM / Win32 helpers
# ---------------------------------------------------------------------------

def _vtable_method(com_ptr: ctypes.c_void_p, slot: int, proto):
    """Bind a WINFUNCTYPE prototype to the COM vtable slot for `com_ptr`."""
    vtable = ctypes.cast(com_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return proto(vtable[slot])


def _release_com(com_ptr: ctypes.c_void_p | None) -> None:
    """Safely Release() a non-null COM interface pointer."""
    if com_ptr and com_ptr.value:
        try:
            _vtable_method(com_ptr, 2, _FN_Release)(com_ptr)
        except Exception:
            pass


def _query_interface(com_ptr: ctypes.c_void_p, iid: GUID) -> ctypes.c_void_p | None:
    """Call IUnknown::QueryInterface and return a new c_void_p or None."""
    out_ptr = ctypes.c_void_p()
    hr = _vtable_method(com_ptr, 0, _FN_QueryInterface)(
        com_ptr, ctypes.byref(iid), ctypes.byref(out_ptr)
    )
    if hr >= 0 and out_ptr.value:
        return out_ptr
    return None


def _consume_cotaskmem_wstr(ptr: ctypes.c_void_p, hr: int) -> str:
    """Read a COM-allocated LPWSTR when HRESULT >= 0 and always free it."""
    try:
        if hr >= 0 and ptr and ptr.value:
            return ctypes.wstring_at(ptr.value) or ""
        return ""
    finally:
        if ptr and ptr.value:
            _ole32.CoTaskMemFree(ptr)


def _get_device_id(device_ptr: ctypes.c_void_p) -> str:
    id_ptr = ctypes.c_void_p()
    hr = _vtable_method(device_ptr, 5, _FN_GetId)(device_ptr, ctypes.byref(id_ptr))
    return _consume_cotaskmem_wstr(id_ptr, hr)


def _get_display_name(session_ctrl_ptr: ctypes.c_void_p) -> str:
    name_ptr = ctypes.c_void_p()
    hr = _vtable_method(session_ctrl_ptr, 4, _FN_GetDisplayName)(
        session_ctrl_ptr, ctypes.byref(name_ptr)
    )
    return _consume_cotaskmem_wstr(name_ptr, hr)


def _extract_process_name_from_session_id(session_id: str) -> str:
    if not session_id:
        return ""

    path_part = session_id
    pipe_idx = path_part.find("|")
    if pipe_idx >= 0 and pipe_idx + 1 < len(path_part):
        path_part = path_part[pipe_idx + 1 :]

    lower_part = path_part.lower()
    pct_b_idx = lower_part.find("%b")
    if pct_b_idx >= 0:
        path_part = path_part[:pct_b_idx]

    path_part = path_part.strip()
    if not path_part or path_part.startswith("@"):
        return ""

    last_slash = max(path_part.rfind("\\"), path_part.rfind("/"))
    file_name = path_part[last_slash + 1 :] if last_slash >= 0 else path_part
    if file_name.lower().endswith(".exe"):
        file_name = file_name[:-4]
    return file_name.strip().lower()


def _get_process_basename_by_pid(pid: int) -> str:
    """Resolve lowercase process basename (without .exe) via OpenProcess + QueryFullProcessImageNameW."""
    if pid <= 0:
        return ""

    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""

    try:
        for buf_chars in (1024, 4096):
            size = wintypes.DWORD(buf_chars)
            buf = ctypes.create_unicode_buffer(buf_chars)
            ctypes.set_last_error(0)
            ok = _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
            if ok:
                base = os.path.basename(buf.value)
                if base.lower().endswith(".exe"):
                    base = base[:-4]
                return base.strip().lower()
            if ctypes.get_last_error() != ERROR_INSUFFICIENT_BUFFER:
                break
        return ""
    finally:
        _kernel32.CloseHandle(handle)


def _resolve_process_name(pid: int, session_ctrl2_ptr: ctypes.c_void_p) -> str:
    name = _get_process_basename_by_pid(pid)
    if name:
        return name

    id_ptr = ctypes.c_void_p()
    hr = _vtable_method(session_ctrl2_ptr, 12, _FN_GetSessionIdentifier)(
        session_ctrl2_ptr, ctypes.byref(id_ptr)
    )
    session_id = _consume_cotaskmem_wstr(id_ptr, hr)
    return _extract_process_name_from_session_id(session_id)


# ---------------------------------------------------------------------------
# Normalization & label formatting helpers
# ---------------------------------------------------------------------------

def _normalize_exe_name(raw: str | None) -> str:
    if not raw:
        return ""
    trimmed = str(raw).strip()
    if trimmed.lower().endswith(".exe"):
        trimmed = trimmed[:-4]
    return trimmed.strip().lower()


def _capitalize_first(value: str) -> str:
    if not value:
        return ""
    return value[0].upper() + value[1:]


def _format_keyword_label(keyword: str) -> str:
    if not keyword:
        return ""
    lower = keyword.strip().lower()
    if lower == "youtube music":
        return "YouTube Music"
    if lower == "spotify":
        return "Spotify"
    return lower.title()


def _format_direct_label(process_name: str, matched_text: str) -> str:
    probe = matched_text or process_name
    if probe:
        lower = probe.lower()
        if "spotify" in lower:
            return "Spotify"
        if "youtube" in lower or "ytmdesktop" in lower:
            return "YouTube Music"
        if lower == "pear-desktop":
            return "Pear Desktop"

    if not process_name:
        return _format_keyword_label(matched_text)
    return _capitalize_first(process_name)


def _format_browser_name(browser_process_name: str) -> str:
    if not browser_process_name:
        return ""
    mapping = {
        "chrome": "Chrome",
        "msedge": "Edge",
        "brave": "Brave",
        "opera": "Opera",
        "vivaldi": "Vivaldi",
        "firefox": "Firefox",
        "zen": "Zen",
    }
    lower = browser_process_name.lower()
    return mapping.get(lower, _capitalize_first(browser_process_name))


def _clamp01(value: float) -> float:
    if value < 0.0:
        return 0.0
    if value > 1.0:
        return 1.0
    return value


def _round_2(value: float) -> float:
    d = Decimal(str(round(value, 5))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(d)


# ---------------------------------------------------------------------------
# Browser window title matching (run once per call across all browser PIDs)
# ---------------------------------------------------------------------------

def _build_browser_window_match_map(
    browser_processes: list[str],
    window_keywords: list[str],
) -> dict[str, str]:
    browser_set = {
        norm for item in browser_processes if (norm := _normalize_exe_name(item))
    }
    keywords = [str(kw) for kw in window_keywords if kw]
    if not browser_set or not keywords:
        return {}

    pid_name_cache: dict[int, str] = {}
    matched_by_browser: dict[str, list[str]] = {}
    seen_lower_by_browser: dict[str, set[str]] = {}

    def enum_cb(hwnd: wintypes.HWND, _lparam: wintypes.LPARAM) -> wintypes.BOOL:
        if not _user32.IsWindowVisible(hwnd):
            return True

        length = _user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True

        win_pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
        pid = int(win_pid.value)
        if pid <= 0:
            return True

        browser_name = pid_name_cache.get(pid)
        if browser_name is None:
            browser_name = _get_process_basename_by_pid(pid)
            pid_name_cache[pid] = browser_name

        if not browser_name or browser_name not in browser_set:
            return True

        buf = ctypes.create_unicode_buffer(length + 1)
        copied = _user32.GetWindowTextW(hwnd, buf, length + 1)
        if copied <= 0:
            return True

        title_lower = buf.value.lower()
        for kw in keywords:
            if kw.lower() in title_lower:
                formatted_kw = _format_keyword_label(kw)
                kw_lower = formatted_kw.lower()
                seen = seen_lower_by_browser.setdefault(browser_name, set())
                if kw_lower not in seen:
                    seen.add(kw_lower)
                    matched_by_browser.setdefault(browser_name, []).append(formatted_kw)

        return True

    cb = WNDENUMPROC(enum_cb)
    _user32.EnumWindows(cb, 0)

    result: dict[str, str] = {}
    for browser_name, labels in matched_by_browser.items():
        if labels:
            browser_display = _format_browser_name(browser_name)
            result[browser_name] = f"{' + '.join(labels)} ({browser_display})"
    return result


# ---------------------------------------------------------------------------
# Config normalization
# ---------------------------------------------------------------------------

def _read_config(config: dict | None) -> tuple[list[str], bool, list[str], list[str]]:
    cfg = config if isinstance(config, dict) else {}

    raw_targets = cfg.get("TargetProcesses")
    targets = list(_DEFAULT_TARGET_PROCESSES) if raw_targets is None else list(raw_targets)

    raw_match_browser = cfg.get("MatchBrowserByWindowTitle")
    match_browser = True if raw_match_browser is None else bool(raw_match_browser)

    raw_browsers = cfg.get("BrowserProcesses")
    browsers = list(_DEFAULT_BROWSER_PROCESSES) if raw_browsers is None else list(raw_browsers)

    raw_keywords = cfg.get("BrowserWindowTitleKeywords")
    keywords = list(_DEFAULT_BROWSER_KEYWORDS) if raw_keywords is None else list(raw_keywords)

    return targets, match_browser, browsers, keywords


# ---------------------------------------------------------------------------
# Controller implementation
# ---------------------------------------------------------------------------

class MusicVolumeController:
    """Controls Windows per-application WASAPI volume for matched music sessions."""

    def adjust_volume(self, config: dict, delta: float) -> dict:
        matched = self._process_render_endpoints(config, "adjust", float(delta), False)
        return self._build_result(matched)

    def toggle_mute(self, config: dict) -> dict:
        current = self._process_render_endpoints(config, "query", 0.0, False)
        if not current:
            return self._empty_result()

        target_mute = self._compute_toggle_mute_target(current)
        updated = self._process_render_endpoints(config, "set_mute", 0.0, target_mute)
        return self._build_result(updated)

    def get_matched_sessions(self, config: dict) -> list[dict]:
        return self._process_render_endpoints(config, "query", 0.0, False)

    @staticmethod
    def _empty_result() -> dict:
        return {
            "found_target": False,
            "matched_count": 0,
            "new_volume": 0.0,
            "is_muted": False,
            "target_summary": "",
        }

    @staticmethod
    def _compute_toggle_mute_target(sessions: list[dict]) -> bool:
        has_active = False
        any_active_unmuted = False
        any_unmuted = False

        for s in sessions:
            if not s["is_muted"]:
                any_unmuted = True
            if s["is_active"]:
                has_active = True
                if not s["is_muted"]:
                    any_active_unmuted = True

        return any_active_unmuted if has_active else any_unmuted

    @classmethod
    def _build_result(cls, matched: list[dict]) -> dict:
        if not matched:
            return cls._empty_result()

        first_active = None
        volume_sum = 0.0
        all_muted = True
        distinct_labels: list[str] = []
        seen_labels: set[str] = set()

        for info in matched:
            volume_sum += info["volume"]
            if not info["is_muted"]:
                all_muted = False
            if first_active is None and info["is_active"]:
                first_active = info
            label = info["matched_label"]
            if label and label.lower() not in seen_labels:
                seen_labels.add(label.lower())
                distinct_labels.append(label)

        if first_active is not None:
            new_volume = first_active["volume"]
            is_muted = first_active["is_muted"]
        else:
            avg = volume_sum / len(matched)
            new_volume = _clamp01(_round_2(avg))
            is_muted = all_muted

        return {
            "found_target": True,
            "matched_count": len(matched),
            "new_volume": new_volume,
            "is_muted": is_muted,
            "target_summary": " + ".join(distinct_labels),
        }

    def _match_session(
        self,
        process_name: str,
        display_name: str,
        norm_targets: list[str],
        match_browser: bool,
        browser_set: set[str],
        browsers: list[str],
        keywords: list[str],
        browser_cache: dict[str, dict[str, str] | None],
    ) -> str:
        if process_name:
            for target in norm_targets:
                if process_name == target:
                    return _format_direct_label(process_name, target)

        if display_name and not display_name.startswith("@"):
            display_lower = display_name.lower()
            for target in norm_targets:
                if target in display_lower:
                    return _format_direct_label(process_name, target)
            for kw in keywords:
                if kw and str(kw).lower() in display_lower:
                    return _format_direct_label(process_name, str(kw))

        if match_browser and process_name and process_name in browser_set:
            cached = browser_cache.get("map")
            if cached is None:
                cached = _build_browser_window_match_map(browsers, keywords)
                browser_cache["map"] = cached
            return cached.get(process_name, "")

        return ""

    def _process_render_endpoints(
        self,
        config: dict | None,
        operation: str,
        delta: float,
        target_mute: bool,
    ) -> list[dict]:
        targets, match_browser, browsers, keywords = _read_config(config)
        norm_targets = [t for raw in targets if (t := _normalize_exe_name(raw))]
        browser_set = {b for raw in browsers if (b := _normalize_exe_name(raw))}
        browser_cache: dict[str, dict[str, str] | None] = {"map": None}
        results: list[dict] = []

        enumerator_ptr = ctypes.c_void_p()
        multimedia_dev = ctypes.c_void_p()
        console_dev = ctypes.c_void_p()
        did_auto_init = False

        try:
            hr = _ole32.CoCreateInstance(
                ctypes.byref(CLSID_MMDeviceEnumerator),
                None,
                CLSCTX_ALL,
                ctypes.byref(IID_IMMDeviceEnumerator),
                ctypes.byref(enumerator_ptr),
            )
            if (hr & 0xFFFFFFFF) == CO_E_NOTINITIALIZED:
                did_auto_init = co_initialize()
                hr = _ole32.CoCreateInstance(
                    ctypes.byref(CLSID_MMDeviceEnumerator),
                    None,
                    CLSCTX_ALL,
                    ctypes.byref(IID_IMMDeviceEnumerator),
                    ctypes.byref(enumerator_ptr),
                )
            if hr < 0 or not enumerator_ptr.value:
                return results

            get_default = _vtable_method(enumerator_ptr, 4, _FN_GetDefaultAudioEndpoint)

            multimedia_id = ""
            hr_multi = get_default(
                enumerator_ptr,
                E_DATA_FLOW_RENDER,
                E_ROLE_MULTIMEDIA,
                ctypes.byref(multimedia_dev),
            )
            if hr_multi >= 0 and multimedia_dev.value:
                multimedia_id = _get_device_id(multimedia_dev)
                self._process_device_sessions(
                    multimedia_dev,
                    norm_targets,
                    match_browser,
                    browser_set,
                    browsers,
                    keywords,
                    browser_cache,
                    operation,
                    delta,
                    target_mute,
                    results,
                )

            hr_console = get_default(
                enumerator_ptr,
                E_DATA_FLOW_RENDER,
                E_ROLE_CONSOLE,
                ctypes.byref(console_dev),
            )
            if hr_console >= 0 and console_dev.value:
                console_id = _get_device_id(console_dev)
                same_device = (
                    bool(multimedia_id)
                    and bool(console_id)
                    and multimedia_id.lower() == console_id.lower()
                )
                if not same_device:
                    self._process_device_sessions(
                        console_dev,
                        norm_targets,
                        match_browser,
                        browser_set,
                        browsers,
                        keywords,
                        browser_cache,
                        operation,
                        delta,
                        target_mute,
                        results,
                    )
        finally:
            _release_com(console_dev)
            _release_com(multimedia_dev)
            _release_com(enumerator_ptr)
            if did_auto_init:
                co_uninitialize(True)

        return results

    def _process_device_sessions(
        self,
        device_ptr: ctypes.c_void_p,
        norm_targets: list[str],
        match_browser: bool,
        browser_set: set[str],
        browsers: list[str],
        keywords: list[str],
        browser_cache: dict[str, dict[str, str] | None],
        operation: str,
        delta: float,
        target_mute: bool,
        results: list[dict],
    ) -> None:
        session_mgr_ptr = ctypes.c_void_p()
        session_enum_ptr = ctypes.c_void_p()

        try:
            hr = _vtable_method(device_ptr, 3, _FN_Activate)(
                device_ptr,
                ctypes.byref(IID_IAudioSessionManager2),
                CLSCTX_ALL,
                None,
                ctypes.byref(session_mgr_ptr),
            )
            if hr < 0 or not session_mgr_ptr.value:
                return

            hr = _vtable_method(session_mgr_ptr, 5, _FN_GetSessionEnumerator)(
                session_mgr_ptr, ctypes.byref(session_enum_ptr)
            )
            if hr < 0 or not session_enum_ptr.value:
                return

            count = ctypes.c_int(0)
            hr = _vtable_method(session_enum_ptr, 3, _FN_GetCount)(
                session_enum_ptr, ctypes.byref(count)
            )
            if hr < 0 or count.value <= 0:
                return

            get_session = _vtable_method(session_enum_ptr, 4, _FN_GetSession)

            for idx in range(count.value):
                ctrl_ptr = ctypes.c_void_p()
                ctrl2_ptr: ctypes.c_void_p | None = None
                vol_ptr: ctypes.c_void_p | None = None

                try:
                    hr = get_session(session_enum_ptr, idx, ctypes.byref(ctrl_ptr))
                    if hr < 0 or not ctrl_ptr.value:
                        continue

                    ctrl2_ptr = _query_interface(ctrl_ptr, IID_IAudioSessionControl2)
                    if not ctrl2_ptr:
                        continue

                    state = ctypes.c_int(0)
                    hr = _vtable_method(ctrl_ptr, 3, _FN_GetState)(ctrl_ptr, ctypes.byref(state))
                    if hr < 0 or state.value == AUDIO_SESSION_STATE_EXPIRED:
                        continue

                    pid = wintypes.DWORD(0)
                    hr = _vtable_method(ctrl2_ptr, 14, _FN_GetProcessId)(
                        ctrl2_ptr, ctypes.byref(pid)
                    )
                    if hr < 0 or pid.value == 0:
                        continue

                    if _vtable_method(ctrl2_ptr, 15, _FN_IsSystemSoundsSession)(ctrl2_ptr) == S_OK:
                        continue

                    process_name = _resolve_process_name(int(pid.value), ctrl2_ptr)
                    display_name = _get_display_name(ctrl_ptr)

                    matched_label = self._match_session(
                        process_name,
                        display_name,
                        norm_targets,
                        match_browser,
                        browser_set,
                        browsers,
                        keywords,
                        browser_cache,
                    )
                    if not matched_label:
                        continue

                    vol_ptr = _query_interface(ctrl_ptr, IID_ISimpleAudioVolume)
                    if not vol_ptr:
                        continue

                    cur_vol_f = ctypes.c_float(0.0)
                    hr = _vtable_method(vol_ptr, 4, _FN_GetMasterVolume)(
                        vol_ptr, ctypes.byref(cur_vol_f)
                    )
                    if hr < 0:
                        continue

                    current_volume = _clamp01(round(float(cur_vol_f.value), 4))

                    cur_mute_i = ctypes.c_int(0)
                    hr = _vtable_method(vol_ptr, 6, _FN_GetMute)(
                        vol_ptr, ctypes.byref(cur_mute_i)
                    )
                    is_muted = bool(cur_mute_i.value) if hr >= 0 else False

                    if operation == "adjust":
                        new_volume = _clamp01(_round_2(current_volume + delta))
                        hr = _vtable_method(vol_ptr, 3, _FN_SetMasterVolume)(
                            vol_ptr, ctypes.c_float(new_volume), ctypes.byref(APP_EVENT_CONTEXT)
                        )
                        if hr >= 0:
                            current_volume = new_volume

                        if delta > 0.0 and is_muted:
                            hr = _vtable_method(vol_ptr, 5, _FN_SetMute)(
                                vol_ptr, 0, ctypes.byref(APP_EVENT_CONTEXT)
                            )
                            if hr >= 0:
                                is_muted = False

                    elif operation == "set_mute":
                        mute_val = 1 if target_mute else 0
                        hr = _vtable_method(vol_ptr, 5, _FN_SetMute)(
                            vol_ptr, mute_val, ctypes.byref(APP_EVENT_CONTEXT)
                        )
                        if hr >= 0:
                            is_muted = bool(target_mute)

                    results.append(
                        {
                            "pid": int(pid.value),
                            "process_name": process_name,
                            "matched_label": matched_label,
                            "volume": _clamp01(current_volume),
                            "is_muted": is_muted,
                            "is_active": state.value == AUDIO_SESSION_STATE_ACTIVE,
                        }
                    )
                finally:
                    _release_com(vol_ptr)
                    _release_com(ctrl2_ptr)
                    _release_com(ctrl_ptr)
        finally:
            _release_com(session_enum_ptr)
            _release_com(session_mgr_ptr)
