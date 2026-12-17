"""Zero-idle-overhead Windows SMTC reader using Python stdlib ctypes + combase.dll."""

from __future__ import annotations

import ctypes
import threading
import time
import uuid

RO_INIT_MULTITHREADED = 1

S_OK = 0x00000000
S_FALSE = 0x00000001
RPC_E_CHANGED_MODE = -2147417850  # 0x80010106
CO_E_NOTINITIALIZED = -2147221008  # 0x800401F0

_SMTC_MANAGER_CLASS = (
    "Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager"
)
_IID_SMTC_MANAGER_STATICS = "{2050c4ee-11a0-57de-aed7-c97c70338245}"
_IID_IASYNC_INFO = "{00000036-0000-0000-C000-000000000046}"

_DEFAULT_MATCH_TOKENS: tuple[str, ...] = (
    "spotify",
    "youtube",
    "ytm",
    "pear",
    "chrome",
    "msedge",
    "brave",
    "opera",
    "vivaldi",
    "firefox",
    "zen",
    "cinhimbnkk",
)

_ASYNC_TIMEOUT_S = 0.15
_ASYNC_POLL_INTERVAL_S = 0.002


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_string(cls, guid_str: str) -> GUID:
        return cls.from_buffer_copy(uuid.UUID(guid_str).bytes_le)


IID_IGlobalSystemMediaTransportControlsSessionManagerStatics = GUID.from_string(
    _IID_SMTC_MANAGER_STATICS
)
IID_IAsyncInfo = GUID.from_string(_IID_IASYNC_INFO)

# Signed Windows system DLL (Smart App Control safe)
_combase = ctypes.WinDLL("combase.dll")

_combase.RoInitialize.argtypes = [ctypes.c_int]
_combase.RoInitialize.restype = ctypes.c_long

_combase.RoUninitialize.argtypes = []
_combase.RoUninitialize.restype = None

_combase.RoGetActivationFactory.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(GUID),
    ctypes.POINTER(ctypes.c_void_p),
]
_combase.RoGetActivationFactory.restype = ctypes.c_long

_combase.WindowsCreateString.argtypes = [
    ctypes.c_wchar_p,
    ctypes.c_uint32,
    ctypes.POINTER(ctypes.c_void_p),
]
_combase.WindowsCreateString.restype = ctypes.c_long

_combase.WindowsDeleteString.argtypes = [ctypes.c_void_p]
_combase.WindowsDeleteString.restype = ctypes.c_long

_combase.WindowsGetStringRawBuffer.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_uint32),
]
_combase.WindowsGetStringRawBuffer.restype = ctypes.c_void_p

# Explicit 64-bit-safe COM/WinRT vtable method signatures
_FN_QUERY_INTERFACE = ctypes.WINFUNCTYPE(
    ctypes.c_long,
    ctypes.c_void_p,
    ctypes.POINTER(GUID),
    ctypes.POINTER(ctypes.c_void_p),
)
_FN_RELEASE = ctypes.WINFUNCTYPE(ctypes.c_uint32, ctypes.c_void_p)
_FN_GET_OUT_PTR = ctypes.WINFUNCTYPE(
    ctypes.c_long,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
)
_FN_GET_STATUS = ctypes.WINFUNCTYPE(
    ctypes.c_long,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_int32),
)
_FN_VECTOR_GET_AT = ctypes.WINFUNCTYPE(
    ctypes.c_long,
    ctypes.c_void_p,
    ctypes.c_uint32,
    ctypes.POINTER(ctypes.c_void_p),
)
_FN_VECTOR_GET_SIZE = ctypes.WINFUNCTYPE(
    ctypes.c_long,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_uint32),
)


def ro_initialize_mta() -> bool:
    """Calls RoInitialize(1). Returns True for S_OK/S_FALSE, False for RPC_E_CHANGED_MODE."""
    hr = _combase.RoInitialize(RO_INIT_MULTITHREADED)
    if hr in (S_OK, S_FALSE):
        return True
    if hr == RPC_E_CHANGED_MODE:
        return False
    raise OSError(f"RoInitialize(1) failed with HRESULT 0x{hr & 0xFFFFFFFF:08X}")


def ro_uninitialize(should_uninit: bool) -> None:
    """Calls RoUninitialize() if should_uninit is True."""
    if should_uninit:
        _combase.RoUninitialize()


def _vtable_method(ptr: int, slot: int, func_type):
    vtable_ptr = ctypes.c_void_p.from_address(ptr).value
    if not vtable_ptr:
        raise OSError("Null COM vtable pointer")
    fn_ptr = ctypes.c_void_p.from_address(
        vtable_ptr + slot * ctypes.sizeof(ctypes.c_void_p)
    ).value
    if not fn_ptr:
        raise OSError(f"Null COM vtable slot {slot}")
    return func_type(fn_ptr)


def _release(ptr: int | None) -> None:
    if ptr:
        try:
            release_fn = _vtable_method(ptr, 2, _FN_RELEASE)
            release_fn(ctypes.c_void_p(ptr))
        except Exception:
            pass


def _query_interface(ptr: int, iid: GUID) -> int:
    qi_fn = _vtable_method(ptr, 0, _FN_QUERY_INTERFACE)
    out_ptr = ctypes.c_void_p(0)
    hr = qi_fn(ctypes.c_void_p(ptr), ctypes.byref(iid), ctypes.byref(out_ptr))
    if hr < 0 or not out_ptr.value:
        raise OSError(f"QueryInterface failed: 0x{hr & 0xFFFFFFFF:08X}")
    return int(out_ptr.value)


def _create_hstring(text: str) -> int:
    hstr = ctypes.c_void_p(0)
    utf16_len = len(text.encode("utf-16-le")) // 2
    hr = _combase.WindowsCreateString(text, utf16_len, ctypes.byref(hstr))
    if hr < 0:
        raise OSError(f"WindowsCreateString failed: 0x{hr & 0xFFFFFFFF:08X}")
    return int(hstr.value or 0)


def _delete_hstring(hstr: int | None) -> None:
    if hstr:
        try:
            _combase.WindowsDeleteString(ctypes.c_void_p(hstr))
        except Exception:
            pass


def _hstring_to_str(hstr: int | None) -> str:
    if not hstr:
        return ""
    length = ctypes.c_uint32(0)
    buf_ptr = _combase.WindowsGetStringRawBuffer(
        ctypes.c_void_p(hstr), ctypes.byref(length)
    )
    if not buf_ptr or length.value == 0:
        return ""
    return ctypes.wstring_at(buf_ptr, length.value)


def _call_get_ptr(obj_ptr: int, slot: int, name: str) -> int:
    fn = _vtable_method(obj_ptr, slot, _FN_GET_OUT_PTR)
    out_ptr = ctypes.c_void_p(0)
    hr = fn(ctypes.c_void_p(obj_ptr), ctypes.byref(out_ptr))
    if hr < 0:
        raise OSError(f"{name} failed: 0x{hr & 0xFFFFFFFF:08X}")
    return int(out_ptr.value or 0)


def _call_get_hstring(obj_ptr: int, slot: int, name: str) -> str:
    hstr = _call_get_ptr(obj_ptr, slot, name)
    try:
        return _hstring_to_str(hstr)
    finally:
        _delete_hstring(hstr)


def _await_async_op(async_op_ptr: int, timeout_s: float = _ASYNC_TIMEOUT_S) -> int:
    async_info_ptr = _query_interface(async_op_ptr, IID_IAsyncInfo)
    try:
        get_status = _vtable_method(async_info_ptr, 7, _FN_GET_STATUS)
        deadline = time.monotonic() + timeout_s
        status = ctypes.c_int32(0)
        while True:
            hr = get_status(ctypes.c_void_p(async_info_ptr), ctypes.byref(status))
            if hr < 0:
                raise OSError(
                    f"IAsyncInfo.get_Status failed: 0x{hr & 0xFFFFFFFF:08X}"
                )
            st = status.value
            if st == 1:  # AsyncStatus.Completed
                break
            if st in (2, 3):  # AsyncStatus.Canceled / Error
                raise OSError(f"WinRT async operation ended with status {st}")
            if time.monotonic() >= deadline:
                raise TimeoutError("WinRT async operation timed out")
            time.sleep(_ASYNC_POLL_INTERVAL_S)
    finally:
        _release(async_info_ptr)

    return _call_get_ptr(async_op_ptr, 8, "IAsyncOperation.GetResults")


def _build_match_tokens(config: dict | None) -> tuple[str, ...]:
    if not isinstance(config, dict):
        return _DEFAULT_MATCH_TOKENS

    extra: list[str] = []
    seen = set(_DEFAULT_MATCH_TOKENS)
    for key in ("TargetProcesses", "BrowserProcesses"):
        values = config.get(key)
        if not isinstance(values, list):
            continue
        for item in values:
            if not isinstance(item, str):
                continue
            token = item.strip().lower()
            if token.endswith(".exe"):
                token = token[:-4]
            if token and token not in seen:
                seen.add(token)
                extra.append(token)
    if not extra:
        return _DEFAULT_MATCH_TOKENS
    return _DEFAULT_MATCH_TOKENS + tuple(extra)


def _matches_aumid(aumid: str, tokens: tuple[str, ...]) -> bool:
    if not aumid:
        return False
    lowered = aumid.lower()
    return any(token in lowered for token in tokens)


def _format_track(artist: str, title: str) -> str:
    clean_artist = artist.strip()
    clean_title = title.strip()
    if clean_artist and clean_title:
        prefix = f"{clean_artist} - "
        if clean_title.casefold().startswith(prefix.casefold()):
            return clean_title
        return f"{clean_artist} - {clean_title}"
    if clean_title:
        return clean_title
    return ""


class MediaInfoProvider:
    """Reads the active music track from Windows SMTC with short-lived caching."""

    def __init__(self, cache_ttl_seconds: float = 1.5) -> None:
        self._cache_ttl = max(0.0, float(cache_ttl_seconds))
        self._manager_ptr: int = 0
        self._cached_track: str = ""
        self._cache_expires_at: float = 0.0
        self._owns_ro_init: bool = False
        self._ro_thread_id: int | None = None

    def get_active_track(self, config: dict | None = None) -> str:
        """Returns formatted 'Artist - Title' or 'Title', or '' if unavailable. Cached for cache_ttl_seconds."""
        now = time.monotonic()
        if now < self._cache_expires_at:
            return self._cached_track

        try:
            track = self._fetch_active_track(config)
        except Exception:
            self.close()
            track = ""

        self._cached_track = track
        self._cache_expires_at = time.monotonic() + self._cache_ttl
        return track

    def close(self) -> None:
        """Releases cached WinRT session manager cleanly."""
        if self._manager_ptr:
            ptr = self._manager_ptr
            self._manager_ptr = 0
            _release(ptr)
        if self._owns_ro_init and self._ro_thread_id == threading.get_ident():
            self._owns_ro_init = False
            self._ro_thread_id = None
            ro_uninitialize(True)

    def _ensure_manager(self) -> int:
        if self._manager_ptr:
            return self._manager_ptr

        class_hstr = _create_hstring(_SMTC_MANAGER_CLASS)
        factory_ptr = 0
        async_op_ptr = 0
        try:
            out_factory = ctypes.c_void_p(0)
            hr = _combase.RoGetActivationFactory(
                ctypes.c_void_p(class_hstr),
                ctypes.byref(
                    IID_IGlobalSystemMediaTransportControlsSessionManagerStatics
                ),
                ctypes.byref(out_factory),
            )
            if hr == CO_E_NOTINITIALIZED:
                if ro_initialize_mta():
                    self._owns_ro_init = True
                    self._ro_thread_id = threading.get_ident()
                hr = _combase.RoGetActivationFactory(
                    ctypes.c_void_p(class_hstr),
                    ctypes.byref(
                        IID_IGlobalSystemMediaTransportControlsSessionManagerStatics
                    ),
                    ctypes.byref(out_factory),
                )
            if hr < 0 or not out_factory.value:
                raise OSError(
                    f"RoGetActivationFactory failed: 0x{hr & 0xFFFFFFFF:08X}"
                )
            factory_ptr = int(out_factory.value)

            # IGlobalSystemMediaTransportControlsSessionManagerStatics::RequestAsync (slot 6)
            async_op_ptr = _call_get_ptr(factory_ptr, 6, "RequestAsync")
            if not async_op_ptr:
                raise OSError("RequestAsync returned null IAsyncOperation")

            manager_ptr = _await_async_op(async_op_ptr, timeout_s=_ASYNC_TIMEOUT_S)
            if not manager_ptr:
                raise OSError("RequestAsync completed with null session manager")

            self._manager_ptr = manager_ptr
            return manager_ptr
        finally:
            _release(async_op_ptr)
            _release(factory_ptr)
            _delete_hstring(class_hstr)

    def _select_session(self, manager_ptr: int, tokens: tuple[str, ...]) -> int:
        # IGlobalSystemMediaTransportControlsSessionManager::GetCurrentSession (slot 6)
        current_session = _call_get_ptr(manager_ptr, 6, "GetCurrentSession")
        if current_session:
            try:
                aumid = _call_get_hstring(
                    current_session, 6, "get_SourceAppUserModelId"
                )
                if _matches_aumid(aumid, tokens):
                    return current_session
            except Exception:
                _release(current_session)
                current_session = 0

        # IGlobalSystemMediaTransportControlsSessionManager::GetSessions (slot 7)
        sessions_view = 0
        try:
            sessions_view = _call_get_ptr(manager_ptr, 7, "GetSessions")
            if sessions_view:
                get_size = _vtable_method(sessions_view, 7, _FN_VECTOR_GET_SIZE)
                size = ctypes.c_uint32(0)
                hr = get_size(ctypes.c_void_p(sessions_view), ctypes.byref(size))
                if hr >= 0 and size.value > 0:
                    get_at = _vtable_method(sessions_view, 6, _FN_VECTOR_GET_AT)
                    for idx in range(size.value):
                        item_ptr = ctypes.c_void_p(0)
                        hr_at = get_at(
                            ctypes.c_void_p(sessions_view),
                            idx,
                            ctypes.byref(item_ptr),
                        )
                        session_ptr = int(item_ptr.value or 0)
                        if hr_at < 0 or not session_ptr:
                            continue
                        try:
                            aumid = _call_get_hstring(
                                session_ptr, 6, "get_SourceAppUserModelId"
                            )
                            if _matches_aumid(aumid, tokens):
                                _release(current_session)
                                return session_ptr
                        except Exception:
                            pass
                        _release(session_ptr)
        except Exception:
            _release(current_session)
            raise
        finally:
            _release(sessions_view)

        return current_session

    def _read_session_track(self, session_ptr: int) -> str:
        async_op_ptr = 0
        props_ptr = 0
        try:
            # IGlobalSystemMediaTransportControlsSession::TryGetMediaPropertiesAsync (slot 7)
            async_op_ptr = _call_get_ptr(
                session_ptr, 7, "TryGetMediaPropertiesAsync"
            )
            if not async_op_ptr:
                return ""
            props_ptr = _await_async_op(async_op_ptr, timeout_s=_ASYNC_TIMEOUT_S)
            if not props_ptr:
                return ""

            # IGlobalSystemMediaTransportControlsSessionMediaProperties::get_Title (slot 6)
            title = _call_get_hstring(props_ptr, 6, "get_Title")
            # IGlobalSystemMediaTransportControlsSessionMediaProperties::get_Artist (slot 9)
            artist = _call_get_hstring(props_ptr, 9, "get_Artist")
            return _format_track(artist, title)
        finally:
            _release(props_ptr)
            _release(async_op_ptr)

    def _fetch_active_track(self, config: dict | None) -> str:
        manager_ptr = self._ensure_manager()
        tokens = _build_match_tokens(config)
        session_ptr = self._select_session(manager_ptr, tokens)
        if not session_ptr:
            return ""
        try:
            return self._read_session_track(session_ptr)
        finally:
            _release(session_ptr)
