from __future__ import annotations

import random
from pathlib import Path

import pytest

from abtest.analyse import Settings, analyse
from abtest.cli import main
from abtest.data import BadData, Data, read

EXAMPLE = Path(__file__).parent.parent / "examples" / "checkout.csv"


def table(rows: list[tuple[object, ...]], columns: str = "user,group,did") -> list[str]:
    return [columns, *(",".join(map(str, r)) for r in rows)]


def test_visits_are_added_up_by_user() -> None:
    d = read(
        table(
            [("u1", "a", 1, 5), ("u1", "a", 1, 7), ("u2", "a", 0, 0), ("u3", "b", 1, 2), ("u4", "b", 0, 0)],
            "user,group,did,spent",
        )
    )
    assert d.is_rate == [True, False]
    assert d.users()["u1"] == ("a", [1.0, 12.0])
    r = analyse(d)
    assert r.groups == {"a": 2, "b": 2}
    assert r.findings[0].result.a.mean == 0.5 and r.findings[1].result.a.mean == 6


def test_someone_in_both_groups_is_left_out() -> None:
    d = read(table([("u1", "a", 1), ("u1", "b", 1), ("u2", "a", 0), ("u3", "a", 1), ("u4", "b", 0), ("u5", "b", 1)]))
    assert "u1" not in d.users()
    assert "1 users were in more than one group" in d.warnings[0]


def test_which_group_is_the_old_one() -> None:
    rows = [("u1", "new", 1), ("u2", "old", 1), ("u3", "bright", 0)]
    assert read(table(rows)).groups == ["old", "bright", "new"]
    assert read(table(rows), control="new").groups[0] == "new"


@pytest.mark.parametrize(
    ("lines", "says"),
    [
        (["user,did"], 'no column "group"'),
        (table([]), "empty"),
        (table([("u1", "a", 1)]), "only one group"),
        (table([("u1", "a", "yes"), ("u2", "b", 1)]), 'line 2: "yes"'),
        (table([("u1", "a"), ("u2", "b", 1)]), "line 2 isn't complete"),
        (table([("u1", "a", "1/2", 1)], "user,group,day,did"), "isn't a day"),
        (["user,group,day", "u1,a,2026-01-01"], "nothing to compare"),
    ],
)
def test_bad_tables_are_explained(lines: list[str], says: str) -> None:
    with pytest.raises(BadData, match=says):
        read(lines)


def make(rng: random.Random, sizes: dict[str, int], rate: dict[str, float]) -> Data:
    return read(table([(f"{g}{i}", g, int(rng.random() < rate[g])) for g, n in sizes.items() for i in range(n)]))


def test_lost_users_are_noticed() -> None:
    rng = random.Random(1)
    even = {"a": 0.1, "b": 0.1}
    assert not any("sizes" in w for w in analyse(make(rng, {"a": 5000, "b": 5100}, even)).warnings)
    assert any("Users got lost" in w for w in analyse(make(rng, {"a": 5000, "b": 5500}, even)).warnings)
    planned = Settings(split={"a": 9, "b": 1})
    assert not any("sizes" in w for w in analyse(make(rng, {"a": 9000, "b": 1010}, even), planned).warnings)
    with pytest.raises(ValueError, match="share above 0 for each of a, b"):
        analyse(make(rng, {"a": 100, "b": 100}, even), Settings(split={"a": 1}))


def test_more_comparisons_need_more_proof() -> None:
    """Ten versions that are all the same: if each may be wrong one time in twenty, one of them soon looks good."""
    rng = random.Random(2)
    wrong = 0
    for _ in range(150):
        names = ["old", *(f"v{i}" for i in range(10))]
        r = analyse(make(rng, dict.fromkeys(names, 300), dict.fromkeys(names, 0.2)))
        wrong += any(f.verdict != "not settled" for f in r.findings)
    assert wrong / 150 < 0.09


def test_too_small_to_matter() -> None:
    rng = random.Random(3)
    d = make(rng, {"a": 30_000, "b": 30_000}, {"a": 0.5, "b": 0.502})
    assert analyse(d, Settings(worth=0.05)).findings[0].verdict == "no difference that matters"
    assert analyse(d, Settings(worth=0.001)).findings[0].verdict == "not settled"


def test_a_few_big_spenders() -> None:
    rng = random.Random(4)
    rows = [(f"u{i}", "ab"[i % 2], 100_000 if i in (4, 6, 9) else round(rng.uniform(0, 50), 2)) for i in range(1000)]
    d = read(table(rows, "user,group,spent"))
    assert any("Try --cap" in w for w in analyse(d).warnings)
    capped = analyse(d, Settings(cap=0.99))
    assert not any("Try --cap" in w for w in capped.warnings)
    assert capped.findings[0].result.a.mean < 30


def test_day_by_day_ends_where_the_whole_does() -> None:
    with open(EXAMPLE, newline="") as f:
        d = read(f, ["bought"])
    r = analyse(d)
    assert len(r.by_day) == 14 and r.days == 14
    assert r.by_day[-1].once == r.findings[0].result
    assert all(p.always.between[0] < p.once.between[0] < p.once.between[1] < p.always.between[1] for p in r.by_day)


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    report = tmp_path / "r.html"
    assert main(["file", str(EXAMPLE), "--before", "spent_before", "--page", str(report)]) == 0
    assert "bought: new is higher than old" in capsys.readouterr().out
    text = report.read_text()
    assert text.count("<svg") == 2 and "day by day" in text
    assert main(["rates", "480/10,000", "560/10000"]) == 0
    assert "+16.7%" in capsys.readouterr().out
    assert main(["plan", "--rate", "10%", "--lift", "20%", "--per-day", "1000"]) == 0
    assert "3,841 users in each group" in capsys.readouterr().out
    assert main(["plan", "--rate", "10%"]) == 1
    assert main(["file", str(tmp_path / "none.csv")]) == 1


def test_a_name_cant_break_the_page(tmp_path: Path) -> None:
    rows = [(f"u{i}", ["old", "<script>x</script>"][i % 2], i % 3 // 2) for i in range(200)]
    (tmp_path / "t.csv").write_text("\n".join(table(rows)))
    assert main(["file", str(tmp_path / "t.csv"), "--page", str(tmp_path / "r.html")]) == 0
    assert "<script>" not in (tmp_path / "r.html").read_text()
