"""Reading scores, dates and names; one person under two numbers; downloads that fail for a moment."""
import numpy as np
import pandas as pd
import pytest

from tennisedge import archive as ar
from tennisedge.common import pretty, same_person


@pytest.mark.parametrize("score, expected", [
    ("6-4 3-6 7-5", (16, 15, 2, 1, 0, 0)), ("7-6(5) 6-1", (13, 7, 2, 0, 1, 0)), ("6-4 4-6 [10-7]", (10, 10, 2, 1, 0, 1)), ("6-7(3) 7-6(8) 6-0", (19, 13, 2, 1, 2, 0)),
    ("4-6 6-2 1-0", (11, 8, 1, 1, 0, 0)), (None, (0, 0, 0, 0, 0, 0)), (float("nan"), (0, 0, 0, 0, 0, 0)), ("6-2 3-6 4-6 7-5 6-4", (26, 23, 3, 2, 0, 0))])
def test_scores(score, expected):
    assert ar.read_score(score) == expected


def test_levels():
    assert [ar.level_of(c) for c in ("M15", "W75", "CH50", "ATP250", "GS", None)] == [15, 75, 80, 250, 2000, 15]


def draw(**changes):
    base = dict(key="E", start="2026-06-01", draw="M", round=1, round_name="Round of 32", ro=5, mid=1, p1=1, p2=2, date=None)
    return base | changes


def test_rounds_of_an_event_stay_in_order_even_when_dates_are_wrong():
    m = pd.DataFrame([draw(mid=1, p1=1, p2=2, date="2026-06-04"), draw(mid=2, p1=1, p2=3, round=2, round_name="Round of 16", ro=6, date="2026-06-03"),
                      draw(mid=3, p1=1, p2=9, draw="Q", round=3, round_name="Qualifying final", ro=2), draw(mid=4, p1=5, p2=6)])
    day = dict(zip(m.mid, ar.days_of(m)))
    monday = ar.day_number("2026-06-01")
    assert day[3] <= day[1] <= day[2]
    assert day[1] == monday + 3 and day[4] == monday + 3                   # a match without a date gets the usual day of its round here


def test_one_person_gets_one_number():
    p = pd.DataFrame(dict(pid=[800_000_001, 700_000_000_009, 710_000_000_009, 800_000_002, 800_000_003, 700_000_000_010], name=["Jan Nowak", "Ján Nowak", "Jan Nowak", "Li Wei", "Li Wei", "Li Wei"],
                          nat=["POL", "POL", "POL", "CHN", "CHN", "CHN"], women=[0, 0, 1, 0, 0, 0]))
    ids = ar.join_players(p, {700_000_000_099: 800_000_001})
    assert ids[700_000_000_009] == 800_000_001 and ids[700_000_000_099] == 800_000_001
    assert 710_000_000_009 not in ids and 700_000_000_010 not in ids          # a woman of that name, and two men who cannot be told apart


@pytest.mark.parametrize("a, b, same", [
    ("Balan, Sara Victoria", "Sara Victoria Balan", True), ("S. V. Balan", "Sara Victoria Balan", True), ("Sara Balan", "Sara Victoria Balan", True), ("Jiangxue HAN", "Han Jiangxue", True),
    ("M Rifqi Fitriadi", "Muhammad Rifqi Fitriadi", True), ("Charlotte CORA--BRUNETON", "Charlotte Cora-Bruneton", True), ("Xin Yu Wang", "Wang Xinyu", True), ("Ana Kowalska", "Anna Kowalska", True),
    ("Łukasz Kubot", "Lukasz Kubot", True), ("Anna Kowalska", "Zofia Kowalska", False), ("Yan Li", "Li Wei", False), ("Jan Nowak", "Jan Kowalski", False), ("", "Jan Nowak", False)])
def test_same_person(a, b, same):
    assert same_person(a, b) is same and same_person(b, a) is same


@pytest.mark.parametrize("raw, shown", [("Jiangxue HAN", "Jiangxue Han"), ("lamiss Houas", "Lamiss Houas"), ("REDA EL AOUNI", "Reda El Aouni"), ("Alex de Minaur", "Alex de Minaur"),
                                        ("AJ Catanzariti", "AJ Catanzariti"), ("Charlotte CORA--BRUNETON", "Charlotte Cora-Bruneton"), (None, "")])
def test_names_for_the_page(raw, shown):
    assert pretty(raw) == shown


class Answer:
    def __init__(self, status, body=b"", modified="Mon"):
        self.status_code, self.body, self.headers = status, body, {"Last-Modified": modified}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise ar.requests.HTTPError(str(self.status_code))

    def iter_content(self, _):
        yield self.body


def files_with(monkeypatch, answers):
    monkeypatch.setattr(ar.time, "sleep", lambda s: None)
    f = ar.Files()
    calls = []

    def get(url, **_):
        calls.append(url)
        return answers.pop(0)
    f.session.get = get
    return f, calls


DB = b"SQLite format 3\0rest"


def test_a_file_that_is_being_replaced_is_not_lost(monkeypatch, tmp_path):
    f, _ = files_with(monkeypatch, [Answer(200, DB), Answer(404), Answer(304)])
    first = f.get("a.db", ["u/"], tmp_path, must=True)
    assert first.read_bytes() == DB
    assert f.get("a.db", ["u/"], tmp_path, must=True) == first                 # missing for a moment: the copy serves
    assert f.get("a.db", ["u/"], tmp_path, must=True) == first                 # unchanged


def test_missing_files(monkeypatch, tmp_path):
    f, calls = files_with(monkeypatch, [Answer(404), Answer(404)])
    assert f.get("b.db", ["u/", "v/"], tmp_path) is None and calls == ["u/b.db", "v/b.db"]
    f, calls = files_with(monkeypatch, [Answer(404)] * 9 + [Answer(200, DB)])
    assert f.get("b.db", ["u/", "v/"], tmp_path, must=True).exists() and len(calls) == 10       # it must exist, so it is asked for again
    f, _ = files_with(monkeypatch, [Answer(200, b"<html>")] * 5)
    with pytest.raises(ar.ArchiveError):
        f.get("c.db", ["u/"], tmp_path, must=True)


def test_newest_reads_the_server_time(tmp_path, monkeypatch):
    monkeypatch.setattr(ar, "NOW", tmp_path)
    assert ar.newest(None) is None
    ar.write_json(tmp_path / "tennis.db.json", dict(modified="Mon, 28 Dec 2026 19:08:31 GMT"))
    assert ar.newest(None).isoformat() == "2026-12-28T19:08:31+00:00"
    assert np.isfinite(ar.newest(None).timestamp())
