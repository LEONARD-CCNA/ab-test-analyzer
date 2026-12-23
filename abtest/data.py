"""Reads a table of what users did, and adds it up for each user."""

from __future__ import annotations

import csv
import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date


class BadData(Exception):
    """The table isn't what it should be. The message says how."""


@dataclass
class Row:
    user: str
    group: str
    day: date | None
    values: list[float]


@dataclass
class Data:
    metrics: list[str]
    is_rate: list[bool]
    rows: list[Row]
    before: dict[str, float] = field(default_factory=dict)
    """What's known of each user from before the test."""
    warnings: list[str] = field(default_factory=list)

    @property
    def groups(self) -> list[str]:
        """The first one named is what the others are compared with."""
        return list(dict.fromkeys(r.group for r in self.rows))

    def users(self) -> dict[str, tuple[str, list[float]]]:
        """
        Everything is counted by user, however many rows there are. A user's visits are alike, so counting each as
        separate would make the result look more certain than it is.
        """
        out: dict[str, tuple[str, list[float]]] = {}
        for r in self.rows:
            _, values = out.setdefault(r.user, (r.group, [0.0] * len(self.metrics)))
            for i, v in enumerate(r.values):
                values[i] = max(values[i], v) if self.is_rate[i] else values[i] + v
        return out


def _number(text: str, line: int, column: str) -> float:
    try:
        v = float(text) if text.strip() else 0.0
    except ValueError:
        v = math.nan
    if not math.isfinite(v):
        raise BadData(f'line {line}: "{text}" in {column} isn\'t a number')
    return v


def read(
    lines: Iterable[str], metrics: list[str] | None = None, control: str | None = None, before: str | None = None
) -> Data:
    reader = csv.DictReader(lines)
    columns = reader.fieldnames or []
    for needed in ("user", "group", *(metrics or []), *([before] if before else [])):
        if needed not in columns:
            raise BadData(f"there's no column \"{needed}\" (there's {', '.join(columns) or 'nothing'})")
    metrics = metrics or [c for c in columns if c not in ("user", "group", "day", before)]
    if not metrics:
        raise BadData("there's nothing to compare: the table has only user, group, and day")
    rows, known = [], {}
    for line, r in enumerate(reader, 2):
        if not r["user"] or not r["group"] or None in r.values():
            raise BadData(f"line {line} isn't complete")
        day = None
        if r.get("day"):
            try:
                day = date.fromisoformat(r["day"])
            except ValueError as e:
                raise BadData(f'line {line}: "{r["day"]}" isn\'t a day like 2026-11-30') from e
        rows.append(Row(r["user"], r["group"], day, [_number(r[m], line, m) for m in metrics]))
        if before:
            known[r["user"]] = _number(r[before], line, before)
    if not rows:
        raise BadData("the table is empty")

    warnings = []
    seen: dict[str, set[str]] = {}
    for x in rows:
        seen.setdefault(x.user, set()).add(x.group)
    both = {u for u, g in seen.items() if len(g) > 1}
    if both:
        # Which version made them do what they did can't be told.
        rows = [x for x in rows if x.user not in both]
        warnings.append(
            f"{len(both):,} users were in more than one group. They're left out. If there are many, something is wrong with how users are divided."
        )
    names = list(dict.fromkeys(x.group for x in rows))
    if control is None:
        control = next((g for g in names if g.lower() in ("a", "control", "old")), min(names, default=""))
    if control not in names:
        raise BadData(f"there's no group \"{control}\" (there's {', '.join(names)})")
    if len(names) < 2:
        raise BadData("there's only one group, so nothing to compare it with")
    rows.sort(key=lambda x: (x.group != control, x.group))
    is_rate = [all(x.values[i] in (0, 1) for x in rows) for i in range(len(metrics))]
    return Data(metrics, is_rate, rows, known, warnings)


def sizes(data: Data) -> Counter[str]:
    return Counter(group for group, _ in data.users().values())
