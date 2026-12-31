"""Programs that end together with this one, also when it is killed: a render left alone would keep the GPU for itself."""
from __future__ import annotations

import os
import subprocess

_job = None

if os.name == "nt":
    import ctypes
    from ctypes import wintypes as w

    class _Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", w.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                    ("e", w.DWORD), ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD)]

    class _Extended(ctypes.Structure):
        _fields_ = [("basic", _Basic), ("io", ctypes.c_uint64 * 6), ("p", ctypes.c_size_t * 4)]

    _k = ctypes.WinDLL("kernel32", use_last_error=True)
    _k.CreateJobObjectW.restype = w.HANDLE
    _k.CreateJobObjectW.argtypes = [w.LPVOID, w.LPCWSTR]
    _k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
    _k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    KILL_ON_CLOSE, CHILDREN_STAY_OUT = 0x2000, 0x1000       # what they start themselves (a service of ACE or VoiceStudio) is looked after elsewhere
    _job = _k.CreateJobObjectW(None, None)                  # Windows closes it when this process is gone, however it went
    _x = _Extended()
    _x.basic.LimitFlags = KILL_ON_CLOSE | CHILDREN_STAY_OUT
    if _job and not _k.SetInformationJobObject(_job, 9, ctypes.byref(_x), ctypes.sizeof(_x)):
        _job = None


def tether(proc: subprocess.Popen) -> subprocess.Popen:
    if _job:
        _k.AssignProcessToJobObject(_job, int(proc._handle))        # refused only when it has ended already
    return proc
