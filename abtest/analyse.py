"""Puts it together: checks the test itself first, then compares, then says in words what came out."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from abtest.compare import Comparison, Group, means, peeking, rates
from abtest.data import Data, sizes
from abtest.distributions import chi_square_tail

Verdict = Literal["higher", "lower", "no difference that matters", "not settled"]


@dataclass
class Settings:
    alpha: float = 0.05
    worth: float = 0.0
    """The smallest relative change that you'd care about."""
    planned: int | None = None
    """Users in each group that the test was planned for. If it's given, looking early is allowed."""
    split: dict[str, float] | None = None
    """How users were meant to be divided, if not equally."""
    cap: float | None = None
    """Cut averages off at this quantile, such as 0.99, so that a few big spenders don't decide."""


@dataclass
class Finding:
    metric: str
    group: str
    control: str
    is_rate: bool
    result: Comparison
    alpha: float
    """The limit for this one comparison, after dividing by how many there are."""
    verdict: Verdict
    narrower: float | None = None
    """How much of the variance went away thanks to what was known from before."""


@dataclass
class Point:
    """What someone would have seen who looked at the end of this day."""

    day: date
    users: int
    once: Comparison
    always: Comparison


@dataclass
class Report:
    groups: dict[str, int]
    mismatch: float
    findings: list[Finding]
    warnings: list[str]
    alpha: float
    days: int = 0
    by_day: list[Point] = field(default_factory=list)
    """For the first metric and the first two groups."""


def mismatch(counts: Counter[str], split: dict[str, float] | None) -> float:
    """
    How likely groups of these sizes are if users were divided as planned. If it's very unlikely, some users went
    missing on the way, and those left can't be compared.
    """
    shares = split or dict.fromkeys(counts, 1.0)
    if set(shares) != set(counts) or min(shares.values()) <= 0:
        raise ValueError(f"the split has to give a share above 0 for each of {', '.join(counts)}")
    n, whole = sum(counts.values()), sum(shares.values())
    x = sum((counts[g] - n * shares[g] / whole) ** 2 / (n * shares[g] / whole) for g in counts)
    return chi_square_tail(x, len(counts) - 1)


def summary(values: list[float]) -> Group:
    mean = math.fsum(values) / len(values)
    return Group(len(values), mean, math.fsum((v - mean) ** 2 for v in values) / max(1, len(values) - 1))


def adjusted(values: dict[str, list[float]], before: dict[str, list[float]]) -> tuple[dict[str, list[float]], float]:
    """
    Takes out what could be known beforehand (CUPED). Someone who spent a lot last month will spend a lot this month in
    either group. That's noise, and without it the same number of users shows smaller differences.
    """
    xy = xx = yy = 0.0
    for g, ys in values.items():
        x, y = summary(before[g]).mean, summary(ys).mean
        for b, v in zip(before[g], ys, strict=True):
            xy += (b - x) * (v - y)
            xx += (b - x) ** 2
            yy += (v - y) ** 2
    if xx == 0 or yy == 0:
        return values, 0.0
    slope = xy / xx
    middle = summary([b for bs in before.values() for b in bs]).mean
    return {
        g: [v - slope * (b - middle) for b, v in zip(before[g], ys, strict=True)] for g, ys in values.items()
    }, xy * xy / (xx * yy)


def judge(c: Comparison, alpha: float, worth: float) -> Verdict:
    if c.p < alpha:
        verdict: Verdict = "higher" if c.difference > 0 else "lower"
    else:
        verdict = "not settled"
    if worth and c.ratio_between and 1 - worth < c.ratio_between[0] and c.ratio_between[1] < 1 + worth:
        return "no difference that matters"  # real or not, it's too small
    return verdict


def analyse(data: Data, s: Settings | None = None) -> Report:
    s = s or Settings()
    groups = data.groups
    control = groups[0]
    counts = sizes(data)
    warnings = list(data.warnings)
    odd = mismatch(counts, s.split)
    if odd < 0.001:
        warnings.append(
            f"The groups aren't the sizes they should be ({', '.join(f'{g} {counts[g]:,}' for g in groups)}; by chance that happens "
            f"{'less than once in a million times' if odd < 1e-6 else f'once in {1 / odd:,.0f} times'}). Users got lost on the way, so don't trust the rest until you know why."
        )
    users = data.users()
    many = len(data.metrics) * (len(groups) - 1)
    alpha = s.alpha / many
    findings = []
    for i, metric in enumerate(data.metrics):
        values: dict[str, list[float]] = {g: [] for g in groups}
        before: dict[str, list[float]] = {g: [] for g in groups}
        for user, (g, v) in users.items():
            values[g].append(v[i])
            before[g].append(data.before.get(user, 0.0))
        is_rate, narrower = data.is_rate[i], None
        if not is_rate:
            everyone = sorted(v for vs in values.values() for v in vs)
            if s.cap:
                top = everyone[min(len(everyone) - 1, math.ceil(s.cap * len(everyone)) - 1)]
                values = {g: [min(v, top) for v in vs] for g, vs in values.items()}
            elif sum(everyone) > 0 and everyone[0] >= 0:
                few = max(1, len(everyone) // 100)
                share = sum(everyone[-few:]) / sum(everyone)
                if share > 0.3:
                    warnings.append(
                        f"{100 * share:.0f}% of all {metric} comes from 1% of the users, so a few of them can tip the result. Try --cap 0.99."
                    )
            if data.before:
                values, narrower = adjusted(values, before)
        a = summary(values[control])
        for g in groups[1:]:
            b = summary(values[g])
            if is_rate:
                yes = [round(x.mean * x.n) for x in (a, b)]
                pair = Group.of_rate(yes[0], a.n), Group.of_rate(yes[1], b.n)
                c = rates(*pair, alpha)
                if min(*yes, a.n - yes[0], b.n - yes[1]) < 10:
                    warnings.append(
                        f"{metric}: fewer than 10 users did or didn't do it in one of the groups. That's too few to say much."
                    )
            else:
                c = means(a, b, alpha)
            if s.planned:
                c = peeking(c, s.planned, alpha)
            findings.append(Finding(metric, g, control, is_rate, c, alpha, judge(c, alpha, s.worth), narrower))
    days = {r.day for r in data.rows if r.day}
    length = (max(days) - min(days)).days + 1 if days else 0
    if length and length % 7:
        warnings.append(
            f"The test ran for {length} days. Weekends differ from weekdays, so it's better to run whole weeks."
        )
    return Report(
        {g: counts[g] for g in groups},
        odd,
        findings,
        warnings,
        s.alpha,
        length,
        daily(data, s) if len(days) > 1 else [],
    )


def daily(data: Data, s: Settings) -> list[Point]:
    """What the first metric looked like at the end of each day, for someone who can't help looking."""
    one, two = data.groups[:2]
    planned = s.planned or max(sizes(data)[one], sizes(data)[two])
    users: dict[str, float] = {}
    sums = {one: [0, 0.0, 0.0], two: [0, 0.0, 0.0]}
    out = []
    rows = sorted((r for r in data.rows if r.day and r.group in sums), key=lambda r: r.day or date.min)
    for i, r in enumerate(rows):
        old = users.get(r.user)
        new = max(old or 0.0, r.values[0]) if data.is_rate[0] else (old or 0.0) + r.values[0]
        users[r.user] = new
        t = sums[r.group]
        t[0] += old is None
        t[1] += new - (old or 0.0)
        t[2] += new * new - (old or 0.0) ** 2
        if i + 1 == len(rows) or rows[i + 1].day != r.day:
            if min(sums[one][0], sums[two][0]) < 2:
                continue
            a, b = (Group.of_sums(int(n), total, squares) for n, total, squares in (sums[one], sums[two]))
            if data.is_rate[0]:
                a, b = (Group.of_rate(round(x.mean * x.n), x.n) for x in (a, b))
                once = rates(a, b, s.alpha)
            else:
                once = means(a, b, s.alpha)
            assert r.day
            out.append(Point(r.day, a.n + b.n, once, peeking(once, planned, s.alpha)))
    return out
