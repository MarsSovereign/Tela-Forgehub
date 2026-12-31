"""Files the user throws away for good: into the system's recycle bin where there is one."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path


class _Operation(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("wFunc", ctypes.c_uint), ("pFrom", ctypes.c_wchar_p), ("pTo", ctypes.c_wchar_p), ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", ctypes.c_int), ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_wchar_p)]


def recycle(files: list[Path]) -> None:
    """Files that are open somewhere stay where they are."""
    files = [f for f in files if f.is_file()]
    if os.name != "nt":
        for f in files:
            f.unlink(missing_ok=True)
        return
    for i in range(0, len(files), 200):
        names = "\0".join(str(f.resolve()) for f in files[i:i + 200]) + "\0"
        # delete | undo allowed, no questions, no messages, no progress window
        ctypes.windll.shell32.SHFileOperationW(ctypes.byref(_Operation(None, 3, names, None, 0x40 | 0x10 | 0x400 | 0x4, 0, None, None)))
