"""Makes up a test of a new checkout page in a shop: python examples/make.py"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

rng = random.Random(20)
with open(Path(__file__).parent / "checkout.csv", "w", newline="") as f:
    out = csv.writer(f, lineterminator="\n")
    out.writerow(["user", "group", "day", "bought", "spent", "spent_before"])
    for i in range(9000):
        group = rng.choice(["old", "new"])
        day = date(2026, 11, 2) + timedelta(rng.randrange(14))
        taste = rng.lognormvariate(6.6, 0.7)  # some people spend more than others, whatever the page looks like
        keen = min(0.6, 0.12 * (taste / 735) ** 0.6 * (1.17 if group == "new" else 1))
        bought = rng.random() < keen
        spent = round(taste * rng.lognormvariate(0, 0.25)) if bought else 0
        before = round(sum(taste * rng.lognormvariate(0, 0.25) for _ in range(12) if rng.random() < keen + 0.1))
        out.writerow([f"u{i:05}", group, day, int(bought), spent, before])
