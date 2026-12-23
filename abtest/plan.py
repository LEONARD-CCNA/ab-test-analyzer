"""How many users a test needs. It has to be decided before the test, not after a look at the result."""

from __future__ import annotations

import math

from abtest.distributions import normal_quantile


def users_for_rate(rate: float, lift: float, alpha: float = 0.05, power: float = 0.8) -> int:
    """Users in each group to notice a change from `rate` to `rate x (1 + lift)`, with a chance of `power`."""
    other = rate * (1 + lift)
    if not (0 < rate < 1 and 0 < other < 1) or lift == 0:
        raise ValueError("the rate has to be between 0% and 100%, before and after, and the change can't be nothing")
    middle = (rate + other) / 2
    same = normal_quantile(1 - alpha / 2) * math.sqrt(2 * middle * (1 - middle))
    apart = normal_quantile(power) * math.sqrt(rate * (1 - rate) + other * (1 - other))
    return math.ceil(((same + apart) / (other - rate)) ** 2)


def users_for_average(
    mean: float, deviation: float, lift: float, alpha: float = 0.05, power: float = 0.8, known_before: float = 0.0
) -> int:
    """`known_before` is how closely the value before the test goes with the value in it (their correlation)."""
    if mean == 0 or lift == 0 or deviation <= 0 or not -1 < known_before < 1:
        raise ValueError(
            "it takes an average that isn't 0, a deviation above 0, a change, and a correlation between -1 and 1"
        )
    z = normal_quantile(1 - alpha / 2) + normal_quantile(power)
    # Two more, because the deviation isn't known exactly.
    return math.ceil(2 * (1 - known_before**2) * (z * deviation / (mean * lift)) ** 2) + 2


def lift_for_rate(rate: float, users: int, alpha: float = 0.05, power: float = 0.8) -> float:
    """The smallest rise that this many users in each group would show."""
    low, high = 1e-6, (1 - 1e-9) / rate - 1
    if users_for_rate(rate, high, alpha, power) > users:
        raise ValueError("so few users can't show any change")
    for _ in range(100):
        middle = (low + high) / 2
        if users_for_rate(rate, middle, alpha, power) > users:
            low = middle
        else:
            high = middle
    return high
