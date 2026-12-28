"""Windows Shell Property System media duration reader."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
from uuid import UUID

from .threads import in_thread


# PKEY_Media_Duration: System.Media.Duration, VT_UI8, units of 100 ns.
_PKEY_MEDIA_DURATION_GUID = "{64440490-4C8B-11D1-8B70-080036B11A03}"
_IID_PROPERTY_STORE = "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"
_VT_UI8 = 21


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def parse(cls, value: str) -> _GUID:
        parsed = UUID(value.strip("{}"))
        return cls.from_buffer_copy(parsed.bytes_le)


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_uint32)]


class _PROPVARIANT_UNION(ctypes.Union):
    _fields_ = [("uhVal", ctypes.c_uint64), ("raw", ctypes.c_ubyte * 16)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_uint16),
        ("wReserved1", ctypes.c_uint16),
        ("wReserved2", ctypes.c_uint16),
        ("wReserved3", ctypes.c_uint16),
        ("value", _PROPVARIANT_UNION),
    ]


@in_thread
def read_windows_media_duration_seconds(path: Path) -> float | None:
    """读取 Windows 属性系统提供的媒体时长; 非 Windows 或属性不可用时返回 None."""
    if os.name != "nt" or not path.is_file():
        return None

    win_dll = ctypes.WinDLL  # type: ignore[attr-defined]
    win_function = ctypes.WINFUNCTYPE  # type: ignore[attr-defined]
    ole32 = win_dll("ole32", use_last_error=True)
    shell32 = win_dll("shell32", use_last_error=True)
    initialized = ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
    should_uninitialize = initialized in (0, 1)
    # RPC_E_CHANGED_MODE 表示线程已用另一种 apartment 初始化, 仍可调用 Shell API.
    if initialized < 0 and initialized != -2147417850:
        return None

    store = ctypes.c_void_p()
    try:
        iid = _GUID.parse(_IID_PROPERTY_STORE)
        get_store = shell32.SHGetPropertyStoreFromParsingName
        get_store.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        get_store.restype = ctypes.c_long
        hr = get_store(str(path), None, 0, ctypes.byref(iid), ctypes.byref(store))
        if hr < 0 or not store.value:
            return None

        vtable = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        release = win_function(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])
        get_value = win_function(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(_PROPERTYKEY),
            ctypes.POINTER(_PROPVARIANT),
        )(vtable[5])
        key = _PROPERTYKEY(_GUID.parse(_PKEY_MEDIA_DURATION_GUID), 3)
        value = _PROPVARIANT()
        hr = get_value(store, ctypes.byref(key), ctypes.byref(value))
        try:
            if hr < 0 or value.vt != _VT_UI8 or value.value.uhVal <= 0:
                return None
            seconds = value.value.uhVal / 10_000_000
            return seconds if seconds > 0 else None
        finally:
            ole32.PropVariantClear(ctypes.byref(value))
            release(store)
            store = ctypes.c_void_p()
    except (OSError, AttributeError, TypeError, ValueError):
        return None
    finally:
        if store.value:
            try:
                vtable = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                win_function(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])(store)
            except (OSError, AttributeError, TypeError):
                pass
        if should_uninitialize:
            ole32.CoUninitialize()
