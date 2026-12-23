"""Compares every formula with scipy's or statsmodels' answer."""

from __future__ import annotations

import math
import random
from itertools import pairwise

import pytest
from scipy import stats
from scipy.optimize import minimize_scalar
from statsmodels.stats.proportion import confint_proportions_2indep, test_proportions_2indep

from abtest.analyse import summary
from abtest.compare import Group, means, rates
from abtest.distributions import chi_square_tail, normal_both_tails, t_both_tails, t_quantile
from abtest.plan import lift_for_rate, users_for_average, users_for_rate

test_proportions_2indep.__test__ = False  # it's not a test for pytest


def test_distributions() -> None:
    for df in (1, 2.5, 7, 30, 412.7, 1e5, 3e6):
        for t in (0, 0.01, 0.5, 1.96, 4, 12, 40):
            assert t_both_tails(t, df) == pytest.approx(2 * stats.t.sf(t, df), rel=1e-7, abs=1e-300)
        for p in (0.6, 0.9, 0.975, 0.9999):
            assert t_quantile(p, df) == pytest.approx(stats.t.ppf(p, df), rel=1e-7)
    for df in (1, 2, 3, 10, 57):
        for x in (0.001, 0.5, 3, 10, 40, 300):
            assert chi_square_tail(x, df) == pytest.approx(stats.chi2.sf(x, df), rel=1e-9, abs=1e-16)
    assert normal_both_tails(8) == pytest.approx(2 * stats.norm.sf(8), rel=1e-12)


Z95 = stats.norm.ppf(0.975)


def score(x: int, n: int, y: int, m: int, d: float) -> float:
    def unlikely(p: float) -> float:
        return -float(stats.binom.logpmf(x, n, p) + stats.binom.logpmf(y, m, p + d))

    low, high = max(0.0, -d), min(1.0, 1 - d)
    p = minimize_scalar(unlikely, bounds=(low, high), method="bounded", options={"xatol": 1e-12}).x
    variance = (p * (1 - p) / n + (p + d) * (1 - p - d) / m) * (n + m) / (n + m - 1)
    return float((y / m - x / n - d) / math.sqrt(variance))


@pytest.mark.parametrize("seed", range(60))
def test_rates(seed: int) -> None:
    rng = random.Random(seed)
    n, m = rng.choice([12, 80, 900, 40_000]), rng.choice([12, 80, 900, 40_000])
    x, y = rng.randint(1, n - 1), rng.randint(1, m - 1)
    c = rates(Group.of_rate(x, n), Group.of_rate(y, m), alpha=0.05)
    theirs = test_proportions_2indep(y, m, x, n, compare="diff", method="score", return_results=False)
    assert c.p == pytest.approx(theirs[1], rel=1e-6, abs=1e-12)
    # statsmodels works out this interval too, but its formula has a count where Miettinen and Nurminen have the size of
    # the group, which shows in the fourth digit. So here the likelihood is climbed directly.
    for d, z in zip(c.between, (Z95, -Z95), strict=True):
        assert score(x, n, y, m, d) == pytest.approx(z, abs=2e-4)
    low, high = confint_proportions_2indep(y, m, x, n, compare="ratio", method="score")
    assert c.ratio_between == (pytest.approx(low, rel=1e-5), pytest.approx(high, rel=1e-5))


@pytest.mark.parametrize("seed", range(40))
def test_means(seed: int) -> None:
    rng = random.Random(seed)
    a = [rng.gammavariate(2, 5) for _ in range(rng.randint(3, 400))]
    b = [rng.gammavariate(2, 5) + rng.uniform(0, 2) for _ in range(rng.randint(3, 400))]
    c = means(summary(a), summary(b))
    theirs = stats.ttest_ind(b, a, equal_var=False)
    assert c.p == pytest.approx(theirs.pvalue, rel=1e-6)
    low, high = theirs.confidence_interval()
    assert c.between == (pytest.approx(low, rel=1e-6), pytest.approx(high, rel=1e-6))


def test_the_p_value_and_both_intervals_agree() -> None:
    """All sorts of results near the limit: 0 is outside one interval exactly when 1 is outside the other."""
    rng = random.Random(1)
    near = 0
    for _ in range(400):
        n, m = rng.randint(50, 3000), rng.randint(50, 3000)
        p = rng.uniform(0.05, 0.9)
        x = round(n * p)
        y = min(
            m - 1,
            max(
                1, round(m * p + rng.choice([-1, 1]) * rng.uniform(1.7, 2.2) * math.sqrt(m * p * (1 - p) * (1 + m / n)))
            ),
        )
        for c in (rates(Group.of_rate(x, n), Group.of_rate(y, m)), means(Group(n, x / n, 0.3), Group(m, y / m, 0.2))):
            sure = c.p < 0.05
            near += 0.01 < c.p < 0.2
            assert sure == (not c.between[0] <= 0 <= c.between[1])
            if c.ratio_between:
                assert sure == (not c.ratio_between[0] <= 1 <= c.ratio_between[1])
    assert near > 300


def test_edges() -> None:
    nothing = rates(Group.of_rate(0, 100), Group.of_rate(0, 100))
    assert nothing.p == 1 and nothing.ratio is None and nothing.between[0] < 0 < nothing.between[1]
    all_of_them = rates(Group.of_rate(50, 50), Group.of_rate(50, 50))
    assert all_of_them.p == 1
    first = rates(Group.of_rate(0, 1000), Group.of_rate(20, 1000))
    assert first.p < 1e-4 and first.between[0] > 0
    gone = rates(Group.of_rate(20, 1000), Group.of_rate(0, 1000))
    assert gone.ratio_between and gone.ratio_between[0] == 0 and gone.ratio_between[1] < 0.5
    same = means(Group(5, 3.0), Group(5, 3.0))
    assert same.p == 1
    with pytest.raises(ValueError, match="5 of 3"):
        Group.of_rate(5, 3)


def test_plan() -> None:
    # The textbook's 3,841 for 10% to 12% (Fleiss, without the continuity correction).
    assert users_for_rate(0.10, 0.20) == 3841
    assert users_for_rate(0.10, 0.20, power=0.9) > 3841 > users_for_rate(0.10, 0.25)
    many = [users_for_average(50, 40, 0.05, known_before=k) for k in (0, 0.5, 0.8)]
    assert all(a > b for a, b in pairwise(many)) and many[2] == pytest.approx(many[0] * 0.36, rel=0.01)
    lift = lift_for_rate(0.1, 3841)
    assert lift == pytest.approx(0.2, abs=1e-3)
