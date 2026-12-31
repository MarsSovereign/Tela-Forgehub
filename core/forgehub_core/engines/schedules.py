"""Sigma schedules for --knots.

Beta schedules follow the usual definition: timesteps at the inverse CDF of a
Beta(a, b) distribution over a 1000-step grid, then the flow-matching shift
s' = shift*t / (1 + (shift-1)*t). beta57 is Beta(0.5, 0.7); beta is
Beta(0.6, 0.6). Pure Python, no scipy.
"""
from __future__ import annotations

import math

BETA_PARAMS = {"beta57": (0.5, 0.7), "beta": (0.6, 0.6)}


def _betacf(a: float, b: float, x: float) -> float:
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)),
                   -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1 + aa * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + aa / c
            c = c if abs(c) > tiny else tiny
            delta = d * c
            h *= delta
        if abs(delta - 1) < 3e-14:
            break
    return h


def beta_cdf(x: float, a: float, b: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1 - front * _betacf(b, a, 1 - x) / b


def beta_ppf(p: float, a: float, b: float) -> float:
    lo, hi = 0.0, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if beta_cdf(mid, a, b) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def knots_for(name: str, steps: int, shift: float, total: int = 1000) -> list[float]:
    a, b = BETA_PARAMS[name]
    out = []
    for i in range(steps):
        t = round(beta_ppf(1 - i / steps, a, b) * (total - 1))
        tt = (t + 1) / total
        out.append(shift * tt / (1 + (shift - 1) * tt))
    return out + [0.0]
