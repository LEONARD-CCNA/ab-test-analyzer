"""How numbers and results are said."""

from __future__ import annotations

from abtest.analyse import Finding, Report


def amount(x: float, is_rate: bool, sign: bool = False) -> str:
    plus = "+" if sign and x > 0 else ""
    if is_rate:
        return f"{plus}{100 * x:.2f}" + (" points" if sign else "%")
    size = abs(x)
    return f"{plus}{x:,.{0 if size >= 1000 else 1 if size >= 100 else 2 if size >= 1 else 4}f}"


def change(x: float) -> str:
    return f"{100 * (x - 1):+.1f}%"


def chance(p: float) -> str:
    return "under 0.0001" if p < 0.0001 else f"{p:.4f}"


def sentence(f: Finding, r: Report) -> str:
    """The answer, for someone who won't read the numbers."""
    c = f.result
    by = change(c.ratio) if c.ratio is not None else amount(c.difference, f.is_rate, True)
    if f.verdict == "no difference that matters":
        return f"{f.metric}: {f.group} and {f.control} differ by too little to matter."
    if f.verdict == "not settled":
        reach = (
            f"anything from {change(c.ratio_between[0])} to {change(c.ratio_between[1])}"
            if c.ratio_between
            else f"anything from {amount(c.between[0], f.is_rate, True)} to {amount(c.between[1], f.is_rate, True)}"
        )
        return f"{f.metric}: not settled. {f.group} came out {by}, but {reach} fits what was seen."
    likely = (
        f", most likely by between {change(c.ratio_between[0])} and {change(c.ratio_between[1])}"
        if c.ratio_between
        else ""
    )
    return f"{f.metric}: {f.group} is {f.verdict} than {f.control} ({by}){likely}."
