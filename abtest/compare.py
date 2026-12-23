"""
Compares two groups. Every comparison gives a p-value and two intervals, one for the difference and one for the ratio.
All three come from the same test, so they never contradict each other: the interval leaves out "no difference" exactly
when the p-value is under the limit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from abtest.distributions import normal_both_tails, normal_quantile, solve, t_both_tails, t_quantile

Interval = tuple[float, float]


@dataclass(frozen=True)
class Group:
    """All that's needed to know of a group. For a rate, every value is 0 or 1."""

    n: int
    mean: float
    variance: float = 0.0

    @staticmethod
    def of_rate(yes: int, n: int) -> Group:
        if not 0 <= yes <= n or n < 1:
            raise ValueError(f"{yes} of {n} can't be")
        p = yes / n
        return Group(n, p, p * (1 - p))

    @staticmethod
    def of_sums(n: int, total: float, squares: float) -> Group:
        mean = total / n
        return Group(n, mean, max(0.0, (squares - n * mean * mean) / (n - 1)) if n > 1 else 0.0)


@dataclass(frozen=True)
class Comparison:
    a: Group
    b: Group
    p: float
    difference: float
    between: Interval
    """The interval for the difference b - a."""
    ratio: float | None
    ratio_between: Interval | None
    """The interval for b / a. It's missing where a is too close to zero to divide by."""


# ---- Rates


def _likely_rate(a: Group, b: Group, difference: float, ratio: float) -> float:
    """
    The most likely rate x for a, if b's is ratio * x + difference. It's where the likelihood stops rising. Multiplied out
    that's a cubic, and it's solved by Newton's steps, or by halving wherever a step would jump too far.
    """
    p, q = a.mean, b.mean
    low, high = max(0.0, -difference / ratio), min(1.0, (1 - difference) / ratio)
    x = min(high, max(low, (a.n * p + b.n * (q - difference) / ratio) / (a.n + b.n)))
    for _ in range(100):
        y = ratio * x + difference
        value = a.n * (p - x) * y * (1 - y) + ratio * b.n * (q - y) * x * (1 - x)
        steep = a.n * (-y * (1 - y) + (p - x) * ratio * (1 - 2 * y)) + ratio * b.n * (
            -ratio * x * (1 - x) + (q - y) * (1 - 2 * x)
        )
        if value > 0:
            low = x
        elif value < 0:
            high = x
        else:
            break
        to = x - value / steep if steep else math.inf
        if not low < to < high:
            to = (low + high) / 2
        done = abs(to - x) < 1e-11  # the next step would be shorter than its square
        x = to
        if done:
            break
    return x


def _rate_score(a: Group, b: Group, difference: float = 0.0, ratio: float = 1.0) -> float:
    """
    How many standard errors the groups are away from "b = ratio x a + difference" (Miettinen and Nurminen's score).
    The standard error is that of the most likely rates for which this would hold.
    """
    p, q = a.mean, b.mean
    x = _likely_rate(a, b, difference, ratio)
    y = min(1.0, max(0.0, ratio * x + difference))
    n = a.n + b.n
    variance = (y * (1 - y) / b.n + ratio * ratio * x * (1 - x) / a.n) * n / (n - 1)
    away = q - ratio * p - difference
    if variance <= 1e-18:
        return 0.0 if abs(away) < 1e-12 else math.copysign(math.inf, away)
    return away / math.sqrt(variance)


def rates(a: Group, b: Group, alpha: float = 0.05) -> Comparison:
    z = normal_quantile(1 - alpha / 2)
    d = b.mean - a.mean
    between = (
        solve(lambda x: _rate_score(a, b, difference=x) - z, -1 + 1e-12, d),
        solve(lambda x: _rate_score(a, b, difference=x) + z, d, 1 - 1e-12),
    )
    if a.mean == 0:
        ratio, ratio_between = None, None
    else:
        ratio = b.mean / a.mean
        high = max(2.0, 2 * ratio)
        while _rate_score(a, b, ratio=high) > -z and high < 1e9:
            high *= 2
        low = 0.0 if b.mean == 0 else solve(lambda x: _rate_score(a, b, ratio=x) - z, 1e-9, ratio)
        ratio_between = (low, solve(lambda x: _rate_score(a, b, ratio=x) + z, max(ratio, 1e-9), high))
    return Comparison(a, b, normal_both_tails(_rate_score(a, b)), d, between, ratio, ratio_between)


# ---- Averages


def means(a: Group, b: Group, alpha: float = 0.05) -> Comparison:
    """Welch's test, which doesn't take for granted that both groups vary equally. The ratio's interval is Fieller's."""
    if min(a.n, b.n) < 2:
        raise ValueError("an average needs at least two users in each group")
    va, vb = a.variance / a.n, b.variance / b.n
    d, v = b.mean - a.mean, va + vb
    if v == 0:
        return Comparison(a, b, 1.0 if d == 0 else 0.0, d, (d, d), b.mean / a.mean if a.mean else None, None)
    df = v * v / (va * va / (a.n - 1) + vb * vb / (b.n - 1))
    t = t_quantile(1 - alpha / 2, df)
    wide = t * math.sqrt(v)
    ratio, ratio_between = None, None
    if a.mean * a.mean > t * t * va:  # otherwise a itself could be zero
        ratio = b.mean / a.mean
        # Which r fit "b - r x a = 0"? A quadratic inequality.
        k = a.mean * a.mean - t * t * va
        middle = a.mean * b.mean / k
        half = math.sqrt(max(0.0, middle * middle - (b.mean * b.mean - t * t * vb) / k))
        ratio_between = (middle - half, middle + half)
    return Comparison(a, b, t_both_tails(d / math.sqrt(v), df), d, (d - wide, d + wide), ratio, ratio_between)


def peeking(c: Comparison, planned: int, alpha: float = 0.05) -> Comparison:
    """
    The same, but it stays right however often you look and whenever you stop. The usual test is right for one look only.
    The price is a wider interval. It's narrowest around `planned` users in each group, which has to be set beforehand.

    This is the normal mixture boundary of Robbins, in the form that Waudby-Smith and others proved for averages.
    """
    v = c.a.variance / c.a.n + c.b.variance / c.b.n
    if v == 0:
        return replace(c, p=1.0, between=(-math.inf, math.inf), ratio_between=None)
    known = 1 / v
    then = planned / (c.a.variance + c.b.variance)
    r = then / (-2 * math.log(alpha) + math.log(1 - 2 * math.log(alpha)))
    s = c.difference * known
    wide = v * math.sqrt((known + r) * math.log((known + r) / (r * alpha * alpha)))
    p = min(1.0, math.sqrt((known + r) / r) * math.exp(-s * s / (2 * (known + r))))
    ratio_between = None
    if c.ratio is not None and abs(c.a.mean) > wide:
        ratio_between = (1 + (c.difference - wide) / c.a.mean, 1 + (c.difference + wide) / c.a.mean)
    return replace(c, p=p, between=(c.difference - wide, c.difference + wide), ratio_between=ratio_between)
