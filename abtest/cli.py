"""The command line."""

from __future__ import annotations

import argparse
import sys
from collections import Counter

from abtest.analyse import Finding, Report, Settings, analyse, judge, mismatch
from abtest.compare import Group, peeking, rates
from abtest.data import BadData, read
from abtest.page import page
from abtest.plan import lift_for_rate, users_for_average, users_for_rate
from abtest.words import amount, chance, sentence


def percent(text: str) -> float:
    """12%, or 0.12."""
    return float(text[:-1]) / 100 if text.endswith("%") else float(text)


def yes_of(text: str) -> tuple[int, int]:
    yes, _, n = text.replace(",", "").partition("/")
    return int(yes), int(n)


def shares(text: str) -> dict[str, float]:
    return {name.strip(): float(share) for name, _, share in (part.partition("=") for part in text.split(","))}


def show(r: Report) -> str:
    out = [f"Look out: {w}\n" for w in r.warnings]
    out += [sentence(f, r) for f in r.findings]
    rows = [("", r.findings[0].control, "other", "difference", "could be", "p-value")]
    for f in r.findings:
        c = f.result
        rows.append(
            (
                f"{f.metric}, {f.group}",
                amount(c.a.mean, f.is_rate),
                amount(c.b.mean, f.is_rate),
                amount(c.difference, f.is_rate, True),
                f"{amount(c.between[0], f.is_rate, True)} to {amount(c.between[1], f.is_rate, True)}",
                chance(c.p),
            )
        )
    widths = [max(len(row[i]) for row in rows) for i in range(6)]
    out += [
        "",
        *(
            "  ".join(x.ljust(w) if i == 0 else x.rjust(w) for i, (x, w) in enumerate(zip(row, widths, strict=True)))
            for row in rows
        ),
    ]
    out += ["", ", ".join(f"{g}: {n:,} users" for g, n in r.groups.items()) + (f", {r.days} days" if r.days else "")]
    if len(r.findings) > 1:
        out.append(f"With {len(r.findings)} comparisons, each has to get under {r.findings[0].alpha:.3g}.")
    for f in r.findings:
        if f.narrower:
            out.append(f"{f.metric}: what was known from before took away {100 * f.narrower:.0f}% of the noise.")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="abtest",
        description="Says whether an A/B test result is real, how big it is, and how many users the next one needs.",
    )
    todo = parser.add_subparsers(dest="do", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--alpha", type=percent, default=0.05, help="how often you accept being fooled by chance (5%%)")
        p.add_argument(
            "--worth", type=percent, default=0.0, metavar="2%", help="smaller changes than this don't matter to you"
        )
        p.add_argument(
            "--planned",
            type=int,
            metavar="N",
            help="users in each group that you planned for: with this you may look before the end",
        )

    p = todo.add_parser("rates", help="compare two rates, such as 480/10000 530/10000")
    p.add_argument("a", type=yes_of, metavar="YES/USERS")
    p.add_argument("b", type=yes_of, metavar="YES/USERS")
    common(p)
    p = todo.add_parser("file", help="analyse a table with user, group, maybe day, and what they did")
    p.add_argument("file")
    p.add_argument("--metric", action="append", help="a column to compare, the most important one first; otherwise all")
    p.add_argument("--control", help="the group to compare the others with")
    p.add_argument("--before", metavar="COLUMN", help="something known from before the test, to take out noise")
    p.add_argument(
        "--split", type=shares, metavar="old=9,new=1", help="how users were meant to be divided, if not equally"
    )
    p.add_argument("--cap", type=float, metavar="0.99", help="cut averages off at this quantile")
    p.add_argument("--page", metavar="FILE", help="write the report as a page")
    common(p)
    p = todo.add_parser("plan", help="how many users does a test need?")
    p.add_argument("--rate", type=percent, metavar="5%", help="for a rate: what it is now")
    p.add_argument("--average", type=float, help="for an average: what it is now")
    p.add_argument("--deviation", type=float, help="and its standard deviation")
    p.add_argument(
        "--known-before",
        type=float,
        default=0.0,
        metavar="0.6",
        help="its correlation with the same thing before the test",
    )
    p.add_argument("--lift", type=percent, metavar="10%", help="the smallest change that you want to notice")
    p.add_argument("--users", type=int, help="or: users in each group that you have, to learn what they can show")
    p.add_argument("--per-day", type=int, help="users a day, both groups together, to get the days too")
    p.add_argument("--power", type=percent, default=0.8, help="how likely you are to notice it (80%%)")
    p.add_argument("--alpha", type=percent, default=0.05)
    a = parser.parse_args(argv)
    try:
        if not 0 < a.alpha < 0.5:
            raise ValueError("alpha has to be above 0 and under 50%")
        if a.do == "rates":
            do_rates(a)
        elif a.do == "file":
            do_file(a)
        else:
            do_plan(a)
    except (BadData, ValueError, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


def do_rates(a: argparse.Namespace) -> None:
    c = rates(Group.of_rate(*a.a), Group.of_rate(*a.b), a.alpha)
    if a.planned:
        c = peeking(c, a.planned, a.alpha)
    counts = Counter({"A": a.a[1], "B": a.b[1]})
    warnings = []
    if mismatch(counts, None) < 0.001:
        warnings.append(
            "The groups are very different in size. If users were meant to be divided equally, some got lost, and the result can't be trusted."
        )
    print(
        show(
            Report(
                dict(counts),
                1,
                [Finding("rate", "B", "A", True, c, a.alpha, judge(c, a.alpha, a.worth))],
                warnings,
                a.alpha,
            )
        )
    )


def do_file(a: argparse.Namespace) -> None:
    with open(a.file, newline="", encoding="utf-8-sig") as f:
        data = read(f, a.metric, a.control, a.before)
    r = analyse(data, Settings(a.alpha, a.worth, a.planned, a.split, a.cap))
    print(show(r))
    if a.page:
        with open(a.page, "w", encoding="utf-8") as f:
            f.write(page(r, f"{r.findings[0].control} against {', '.join(list(r.groups)[1:])}"))
        print(f"\nThe report is in {a.page}")


def do_plan(a: argparse.Namespace) -> None:
    if a.rate and a.users:
        lift = lift_for_rate(a.rate, a.users, a.alpha, a.power)
        print(
            f"With {a.users:,} users in each group you'd notice a rise from {amount(a.rate, True)} to {amount(a.rate * (1 + lift), True)} ({lift:+.1%})."
        )
        return
    if a.lift is None or (a.rate is None) == (a.average is None):
        raise ValueError("say --rate and --lift, or --average, --deviation and --lift, or --rate and --users")
    if a.rate is not None:
        n = users_for_rate(a.rate, a.lift, a.alpha, a.power)
    else:
        n = users_for_average(a.average, a.deviation or 0, a.lift, a.alpha, a.power, a.known_before)
    print(f"{n:,} users in each group, {2 * n:,} together.")
    if a.per_day:
        days = -(-2 * n // a.per_day)
        weeks = -(-days // 7)
        print(
            f"At {a.per_day:,} a day that's {days} days, so run it for {weeks} whole week{'s' if weeks != 1 else ''}."
        )
