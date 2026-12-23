"""Runs thousands of made-up tests whose truth is known, and counts how often the answer is wrong."""

from __future__ import annotations

import math
import random

from abtest.analyse import adjusted, summary
from abtest.compare import Comparison, Group, means, peeking, rates
from abtest.plan import users_for_average, users_for_rate


def draw(rng: random.Random, n: int, p: float) -> int:
    """How many of n said yes. Close enough to the real thing for n in the hundreds, and fast."""
    return min(n, max(0, round(rng.gauss(n * p, math.sqrt(n * p * (1 - p))))))


def test_no_difference_is_called_one_in_5_percent() -> None:
    rng = random.Random(1)
    wrong = sum(
        rates(Group.of_rate(draw(rng, 2000, 0.1), 2000), Group.of_rate(draw(rng, 1500, 0.1), 1500)).p < 0.05
        for _ in range(3000)
    )
    assert 0.04 < wrong / 3000 < 0.06


def test_the_intervals_hold_the_truth_95_times_in_100() -> None:
    rng = random.Random(2)
    inside = ratio_inside = 0
    for _ in range(1500):
        c = rates(Group.of_rate(draw(rng, 900, 0.2), 900), Group.of_rate(draw(rng, 1100, 0.26), 1100))
        inside += c.between[0] < 0.06 < c.between[1]
        assert c.ratio_between
        ratio_inside += c.ratio_between[0] < 1.3 < c.ratio_between[1]
    assert 0.935 < inside / 1500 < 0.965 and 0.935 < ratio_inside / 1500 < 0.965

    inside = 0
    for _ in range(1500):
        a, b = ([rng.expovariate(1 / m) for _ in range(120)] for m in (10, 13))
        c = means(summary(a), summary(b))
        assert c.ratio_between
        inside += c.ratio_between[0] < 1.3 < c.ratio_between[1]
    assert 0.93 < inside / 1500 < 0.965


def test_the_plan_delivers_its_power() -> None:
    rng = random.Random(3)
    n = users_for_rate(0.1, 0.2)
    found = sum(
        rates(Group.of_rate(draw(rng, n, 0.1), n), Group.of_rate(draw(rng, n, 0.12), n)).p < 0.05 for _ in range(3000)
    )
    assert 0.77 < found / 3000 < 0.83
    n = users_for_average(20, 15, 0.2)
    found = sum(
        means(summary([rng.gauss(20, 15) for _ in range(n)]), summary([rng.gauss(24, 15) for _ in range(n)])).p < 0.05
        for _ in range(1500)
    )
    assert 0.76 < found / 1500 < 0.84


def test_looking_every_day() -> None:
    """
    Twenty looks, stopping at the first "significant" one, with no difference at all. The usual test is fooled a quarter
    of the time. The one made for looking isn't.
    """
    rng = random.Random(4)
    tests = 600
    fooled = {"once": 0, "always": 0}
    for _ in range(tests):
        x = y = n = 0
        seen = {"once": False, "always": False}
        for _ in range(20):
            x, y, n = x + draw(rng, 500, 0.1), y + draw(rng, 500, 0.1), n + 500
            c = rates(Group.of_rate(x, n), Group.of_rate(y, n))
            seen["once"] |= c.p < 0.05
            seen["always"] |= peeking(c, 10_000).p < 0.05
        for k in fooled:
            fooled[k] += seen[k]
    assert fooled["once"] / tests > 0.2
    assert fooled["always"] / tests < 0.05


def test_the_range_for_looking_agrees_with_its_p_value() -> None:
    rng = random.Random(5)
    for _ in range(300):
        n = rng.randint(200, 20_000)
        c: Comparison = peeking(rates(Group.of_rate(draw(rng, n, 0.1), n), Group.of_rate(draw(rng, n, 0.12), n)), 5000)
        assert (c.p < 0.05) == (not c.between[0] <= 0 <= c.between[1])


def test_what_was_known_before_makes_it_sharper_and_not_wrong() -> None:
    rng = random.Random(6)
    wide = narrow = inside = 0.0
    for _ in range(400):
        values: dict[str, list[float]] = {"a": [], "b": []}
        before: dict[str, list[float]] = {"a": [], "b": []}
        for g, effect in (("a", 0), ("b", 3)):
            for _ in range(150):
                taste = rng.gauss(50, 12)
                before[g].append(taste + rng.gauss(0, 5))
                values[g].append(taste + rng.gauss(0, 5) + effect)
        plain = means(summary(values["a"]), summary(values["b"]))
        less, share = adjusted(values, before)
        sharp = means(summary(less["a"]), summary(less["b"]))
        wide += plain.between[1] - plain.between[0]
        narrow += sharp.between[1] - sharp.between[0]
        inside += sharp.between[0] < 3 < sharp.between[1]
        assert 0.5 < share < 0.9
    assert narrow < 0.65 * wide
    assert 0.92 < inside / 400 < 0.98
