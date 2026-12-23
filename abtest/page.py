"""The report as a page: one file that can be mailed around."""

from __future__ import annotations

from html import escape

from abtest.analyse import Finding, Point, Report
from abtest.words import amount, chance, change, sentence

STYLE = """
:root{color-scheme:light dark;--page:#f7f8fa;--card:#fff;--ink:#191c22;--quiet:#5f6570;--line:#dfe2e8;--axis:#8a919e;--one:#257de0;--two:#f47230;--warn:#fff3d6}
@media(prefers-color-scheme:dark){:root{--page:#0f1114;--card:#191c21;--ink:#eceef2;--quiet:#9ca3af;--line:#2c3037;--axis:#6b7280;--one:#338ced;--two:#e76624;--warn:#3a2f12}}
*{box-sizing:border-box}body{margin:0 auto;max-width:56rem;padding:1.2rem 1rem 3rem;font:16px/1.55 system-ui,sans-serif;background:var(--page);color:var(--ink)}
h1{font-size:1.4rem;margin:.2rem 0 1rem}h2{font-size:1.05rem;margin:0 0 .4rem}.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1rem 1.2rem;margin:0 0 .9rem}.warn{background:var(--warn)}
.quiet{color:var(--quiet);font-size:.9rem}p{margin:.3rem 0}.wide{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.93rem}th{font-weight:400;color:var(--quiet);text-align:right}td{text-align:right;border-top:1px solid var(--line)}th,td{padding:.4rem .5rem;white-space:nowrap}th:first-child,td:first-child{text-align:left}
svg{display:block;width:100%;height:auto}svg text{fill:var(--quiet);font-size:13px}svg .name{fill:var(--ink)}.grid{stroke:var(--line)}.zero{stroke:var(--axis)}.once{fill:var(--two)}.always{fill:var(--one)}.bar{stroke:var(--one);stroke-width:6;stroke-linecap:round}.dot{fill:var(--card);stroke:var(--one);stroke-width:3}.path{fill:none;stroke:var(--ink);stroke-width:2}
@media(max-width:560px){svg text{font-size:24px}}
.key{display:flex;flex-wrap:wrap;gap:.2rem 1.2rem;font-size:.9rem;color:var(--quiet)}.key i{display:inline-block;width:1.1rem;height:.7rem;border-radius:3px;margin-right:.4rem}
"""


def ticks(low: float, high: float) -> list[float]:
    size = next(s * 10**e for e in range(-6, 9) for s in (1, 2, 5) if (high - low) / (s * 10**e) <= 7)
    return [i * size for i in range(round(low / size) - 1, round(high / size) + 2) if low <= i * size <= high]


def intervals(findings: list[Finding]) -> str:
    """Each comparison as a line: where the real change could be. It touches 0 if nothing is settled."""
    shown = [f for f in findings if f.result.ratio_between]
    if not shown:
        return ""
    ends = [100 * (v - 1) for f in shown for v in f.result.ratio_between or ()]
    pad = 0.06 * (max(*ends, 0) - min(*ends, 0)) or 1
    low, high = min(*ends, 0) - pad, max(*ends, 0) + pad
    left, right, row = 210, 780, 46

    def at(v: float) -> float:
        return round(left + (right - left) * (v - low) / (high - low), 1)

    tall = row * len(shown) + 34
    out = [f'<svg viewBox="0 0 800 {tall}" role="img" aria-label="Where the real changes could be">']
    for t in ticks(low, high):
        x = at(t)
        out.append(
            f'<line class="{"zero" if t == 0 else "grid"}" x1="{x}" x2="{x}" y1="0" y2="{tall - 26}"/><text x="{x}" y="{tall - 8}" text-anchor="middle">{f"{t:+g}%" if t else "0"}</text>'
        )
    for i, f in enumerate(shown):
        a, b = f.result.ratio_between or (1, 1)
        y = row * i + 24
        out.append(f'<text class="name" x="0" y="{y + 5}">{escape(f"{f.metric}, {f.group}")[:40]}</text>')
        out.append(
            f'<g><title>{change(a)} to {change(b)}</title><line class="bar" x1="{at(100 * (a - 1))}" x2="{at(100 * (b - 1))}" y1="{y}" y2="{y}"/><circle class="dot" cx="{at(100 * ((f.result.ratio or 1) - 1))}" cy="{y}" r="7"/></g>'
        )
    return "".join([*out, "</svg>"])


def running(points: list[Point], is_rate: bool) -> str:
    """What someone would have seen who looked every day, with the usual interval and with the one made for looking."""
    scale = 100 if is_rate else 1
    # The first days are wild. Cut the picture off so that the rest can be read.
    reach = max(max(abs(v) for v in p.always.between) for p in points[len(points) // 4 :]) * scale * 1.05 or 1
    left, right, top, bottom = 60, 780, 10, 270

    def x(i: int) -> float:
        return round(left + (right - left) * i / (len(points) - 1), 1)

    def y(v: float) -> float:
        return round(min(bottom, max(top, (top + bottom) / 2 - (bottom - top) / 2 * v * scale / reach)), 1)

    def band(which: str) -> str:
        ends = [getattr(p, which).between for p in points]
        there = [f"{x(i)},{y(e[1])}" for i, e in enumerate(ends)]
        back = [f"{x(i)},{y(e[0])}" for i, e in reversed(list(enumerate(ends)))]
        return f'<polygon class="{which}" opacity="{0.25 if which == "always" else 0.45}" points="{" ".join(there + back)}"/>'

    out = ['<svg viewBox="0 0 800 300" role="img" aria-label="The difference at the end of each day">']
    for t in ticks(-reach, reach):
        out.append(
            f'<line class="{"zero" if t == 0 else "grid"}" x1="{left}" x2="{right}" y1="{y(t / scale)}" y2="{y(t / scale)}"/><text x="{left - 8}" y="{y(t / scale) + 4}" text-anchor="end">{f"{t:+g}" if t else "0"}</text>'
        )
    out += [
        band("always"),
        band("once"),
        f'<polyline class="path" points="{" ".join(f"{x(i)},{y(p.once.difference)}" for i, p in enumerate(points))}"/>',
    ]
    every = max(1, len(points) // 7)
    for i, p in enumerate(points):
        if i % every == 0:
            out.append(f'<text x="{x(i)}" y="292" text-anchor="middle">{p.day.day} {p.day:%b}</text>')
        wide = (right - left) / (len(points) - 1)
        ends = [amount(v, is_rate, True) for v in (*p.once.between, *p.always.between)]
        out.append(
            f'<rect x="{x(i) - wide / 2}" y="{top}" width="{wide}" height="{bottom - top}" fill="transparent"><title>{p.day.day} {p.day:%b}, {p.users:,} users: {amount(p.once.difference, is_rate, True)}\none look: {ends[0]} to {ends[1]}\nany number of looks: {ends[2]} to {ends[3]}</title></rect>'
        )
    return "".join([*out, "</svg>"])


def page(r: Report, title: str) -> str:
    many = len(r.findings) > 1
    rows = "".join(
        f"<tr><td>{escape(f.metric)}, {escape(f.group)}</td><td>{amount(f.result.a.mean, f.is_rate)}</td><td>{amount(f.result.b.mean, f.is_rate)}</td>"
        f"<td>{amount(f.result.difference, f.is_rate, True)}</td><td>{amount(f.result.between[0], f.is_rate, True)} to {amount(f.result.between[1], f.is_rate, True)}</td><td>{chance(f.result.p)}</td></tr>"
        for f in r.findings
    )
    control = escape(r.findings[0].control)
    out = [
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title><link rel="icon" href="data:,"><style>{STYLE}</style></head><body><h1>{escape(title)}</h1>',
        *(f'<div class="card warn">{escape(w)}</div>' for w in r.warnings),
        '<div class="card"><h2>What came out</h2>',
        *(f"<p>{escape(sentence(f, r))}</p>" for f in r.findings),
        f'<p class="quiet">{", ".join(f"{escape(g)}: {n:,} users" for g, n in r.groups.items())}{f", {r.days} days" if r.days else ""}</p></div>',
        f'<div class="card"><h2>Where the real change could be, against {control}</h2>{intervals(r.findings)}</div>',
        f'<div class="card wide"><table><thead><tr><th></th><th>{control}</th><th>other</th><th>difference</th><th>could be</th><th>p-value</th></tr></thead><tbody>{rows}</tbody></table>',
        f'<p class="quiet">With {len(r.findings)} comparisons, each has to reach a p-value under {r.findings[0].alpha:.3g}, so that all of them together stay within {r.alpha:g}. The ranges are widened to match.</p>'
        if many
        else "",
        "</div>",
    ]
    if len(r.by_day) > 2:
        f = r.findings[0]
        out.append(
            f'<div class="card"><h2>{escape(f.metric)}, {escape(f.group)} minus {control}, day by day{", in points" if f.is_rate else ""}</h2>{running(r.by_day, f.is_rate)}'
            '<div class="key"><span><i style="background:var(--two)"></i>right for one look at the end</span><span><i style="background:var(--one)"></i>right however often you look</span></div>'
            "<p class=\"quiet\">If you look every day and stop as soon as the orange band leaves 0, you'll often find a difference that isn't there. The blue one allows for that.</p></div>"
        )
    return "".join([*out, "</body></html>\n"])
