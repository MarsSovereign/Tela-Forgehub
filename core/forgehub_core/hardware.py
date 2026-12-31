"""CPU, memory and GPU readings for the floating hardware window (no extra packages)."""
from __future__ import annotations

import ctypes
import os
import subprocess

_last: tuple[int, int] | None = None


class _Mem(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong), ("total_virtual", ctypes.c_ulonglong),
                ("avail_virtual", ctypes.c_ulonglong), ("avail_ext", ctypes.c_ulonglong)]


def host() -> dict:
    """{cpu: percent since the last call, ram_used, ram_total (MiB)}; zeros where the system does not tell."""
    global _last
    if os.name != "nt":
        return {"cpu": 0, "ram_used": 0, "ram_total": 0}
    k = ctypes.windll.kernel32
    m = _Mem(length=ctypes.sizeof(_Mem))
    k.GlobalMemoryStatusEx(ctypes.byref(m))
    idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
    k.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    now = (idle.value, kernel.value + user.value)      # kernel time includes idle
    cpu = 0
    if _last and now[1] > _last[1]:
        cpu = round(100 * (1 - (now[0] - _last[0]) / (now[1] - _last[1])))
    _last = now
    return {"cpu": max(0, min(100, cpu)), "ram_used": (m.total - m.avail) >> 20, "ram_total": m.total >> 20}


def vram_tiers(total_gb: float) -> dict[str, float]:
    """Careful / usual / bold VRAM budgets for a card of this size (the WebUI's steps); empty when no card is known."""
    t = round(total_gb, 1)
    if t <= 0:
        return {}
    for limit, low, mid, high in ((7, 3, 4.5, min(t - 0.8, 5)), (9, 4.5, 6, min(t - 1.2, 6.8)), (11, 5.5, 7, min(t - 1.5, 8.5)),
                                  (13.5, 6.5, 9, min(t - 1.5, 10.5)), (17.5, 8, 12, min(t - 2, 14))):
        if t <= limit:
            break
    else:
        mid = max(12, int(t - 6)) if t <= 27.5 else max(16, int(t - 7))
        low = max(10, round(mid * 0.67)) if t <= 27.5 else max(12, round(mid * 0.75))
        high = max(mid + 1, int(t - 3)) if t <= 27.5 else max(mid + 2, int(t - 4.5))
    return {"low": low, "mid": mid, "high": round(max(mid, high), 1), "total": t}


def gpus() -> list[dict]:
    q = "name,memory.used,memory.total,utilization.gpu,temperature.gpu,power.draw"
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        r = subprocess.run(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits"], capture_output=True, text=True,
                           timeout=5, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for line in r.stdout.splitlines():
        v = [x.strip() for x in line.split(",")]
        if len(v) != 6:
            continue

        def num(s: str) -> int:
            try:
                return round(float(s))
            except ValueError:
                return 0                              # "[N/A]" on some cards
        out.append({"name": v[0], "mem_used": num(v[1]), "mem_total": num(v[2]), "util": num(v[3]), "temp": num(v[4]), "power": num(v[5])})
    return out
