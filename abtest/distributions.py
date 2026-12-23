"""The three distributions that the tests need, worked out here so that there's nothing to install."""

from __future__ import annotations

import math
from collections.abc import Callable
from statistics import NormalDist

_normal = NormalDist()
normal_quantile = _normal.inv_cdf


def normal_both_tails(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2))


def _beta(x: float, a: float, b: float) -> float:
    """The regularised incomplete beta function, by its continued fraction (Lentz's method)."""
    if x <= 0 or x >= 1:
        return float(x >= 1)
    if x > (a + 1) / (a + b + 2):
        return 1 - _beta(1 - x, b, a)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x)) / a
    tiny = 1e-300
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d or tiny)
    f = d
    for m in range(1, 10_000):
        for top in (
            m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
            -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1)),
        ):
            d = 1 / ((1 + top * d) or tiny)
            c = (1 + top / c) or tiny
            f *= c * d
        if abs(c * d - 1) < 1e-15:
            break
    return front * f


def t_both_tails(t: float, df: float) -> float:
    return _beta(df / (df + t * t), df / 2, 0.5)


def t_quantile(p: float, df: float) -> float:
    """For p above a half."""
    tail = 2 * (1 - p)
    high = 2.0
    while t_both_tails(high, df) > tail:
        high *= 2
    return solve(lambda t: t_both_tails(t, df) - tail, 0, high)


def chi_square_tail(x: float, df: int) -> float:
    """How likely a sum of df squared normals is above x."""
    if x <= 0:
        return 1.0
    a, half = df / 2, x / 2
    front = math.exp(a * math.log(half) - half - math.lgamma(a))
    if half < a + 1:
        term = total = 1 / a
        n = a
        while term > total * 1e-17:
            n += 1
            term *= half / n
            total += term
        return 1 - front * total
    tiny = 1e-300
    b = half + 1 - a
    c, d = 1 / tiny, 1 / b
    f = d
    for i in range(1, 10_000):
        top = -i * (i - a)
        b += 2
        d = 1 / ((top * d + b) or tiny)
        c = (b + top / c) or tiny
        f *= c * d
        if abs(c * d - 1) < 1e-15:
            break
    return front * f


def solve(f: Callable[[float], float], low: float, high: float) -> float:
    """
    Where f changes its sign between low and high. It aims along the line between both ends, and lowers the end that
    stays put (the Illinois method). Where that doesn't shrink the gap enough, it halves.
    """
    f_low, f_high = f(low), f(high)
    for turn in range(200):
        gap = high - low
        if gap <= 1e-12 * max(abs(low), abs(high)):
            break
        middle = (low + high) / 2
        if turn % 4 != 3 and math.isfinite(f_low) and math.isfinite(f_high):
            aim = high - f_high * gap / (f_high - f_low)
            if low < aim < high:
                middle = aim
        value = f(middle)
        if abs(value) < 1e-13:  # rounding makes the rest of the way pointless
            return middle
        if (value > 0) == (f_high > 0):
            high, f_high = middle, value
            f_low /= 2
        else:
            low, f_low = middle, value
            f_high /= 2
    return (low + high) / 2
