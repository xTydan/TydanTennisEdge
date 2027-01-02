"""One whole refresh on an invented world, without the network."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

from tennisedge import archive, build, odds
from tennisedge.common import day_date, day_number, iso
from tests.world import matches, people

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def refresh(monkeypatch, tmp_path):
    m, _ = matches(weeks=60)
    who = people()
    last = int(m.day.max())
    now = datetime.fromisoformat(day_date(last + 1)).replace(tzinfo=timezone.utc) + timedelta(hours=18)
    today = day_number(now)
    coming = m.iloc[-4:].copy()
    coming["mid"], coming["done"], coming["status"], coming["day"], coming["start_day"], coming["y"] = [91, 92, 93, 94], 0, "TP", today, today - 1, 0
    coming["p1"], coming["p2"] = [1, 3, 2, 4], [5, 7, 6, 8]
    coming[["g1", "g2", "s1", "s2", "sp1", "sw1", "sp2", "sw2", "pin1", "pin2"]] = [0, 0, 0, 0] + [float("nan")] * 6
    state = dict(m=pd.concat([m, coming], ignore_index=True), now=now)
    names = dict(zip(who.pid, who.name))
    tomorrow = now + timedelta(hours=14)

    def quotes(at, ahead):
        q = lambda b, i, k1, k2: odds.quote(b, names[i[0]], names[i[1]], tomorrow, k1, k2)  # noqa: E731
        return dict(superbet=[q("superbet", (1, 5), 4.8, 1.17), q("superbet", (3, 7), 1.75, 2.05)], pinnacle=[q("pinnacle", (5, 1), 1.9, 1.95)]), dict(etoto="HTTP 403")
    monkeypatch.setattr(archive, "load", lambda now=None: (state["m"], who))
    monkeypatch.setattr(archive, "newest", lambda now: state["now"] - timedelta(minutes=20))
    monkeypatch.setattr(odds, "read_all", quotes)
    monkeypatch.setattr(build, "FEWER", 0)
    run = lambda: build.build(state["now"], tmp_path / "site", ROOT / "models", tmp_path / "data", tmp_path / "details")  # noqa: E731
    return state, run, tmp_path, names


def test_a_whole_refresh(refresh):
    state, run, folder, names = refresh
    page = run()
    by = {x["mid"]: x for x in page["matches"]}
    assert set(by) == {91, 92, 93, 94} and all(x["state"] == "pre" and 0 < x["model"] < 1 for x in by.values())
    assert by[91]["starts"] == iso(state["now"] + timedelta(hours=14)) and by[93]["starts"] is None
    assert [o["book"] for o in by[91]["odds"]] == ["superbet", "pinnacle"] and by[91]["odds"][1]["k1"] == 1.95                # turned to the order of the draw
    assert by[91]["market"] is not None and by[93]["market"] is None
    assert page["picks"] and all(p["ev"] >= page["rules"]["min_ev"] and p["book"] == "superbet" for p in page["picks"])
    assert len(page["history"]) == len(page["picks"]) and page["history"][0]["status"] == "pending"
    notes = {s["name"]: s for s in page["sources"]}
    assert notes["Superbet"]["ok"] and notes["Etoto"]["note"] == "HTTP 403" and not notes["Etoto"]["ok"]
    d = json.loads((folder / "site" / "data" / "match-91.json").read_text())
    assert sum(d["sets"]) == pytest.approx(1, abs=1e-3) and d["players"][0]["name"] == names[1] and len(d["players"][0]["last"]) == 10 and d["margin"][0] == -13
    assert sum(d["reasons"].values()) == pytest.approx(__import__("math").log(d["model"] / (1 - d["model"])), abs=0.02)         # the reasons add up to the forecast
    players = json.loads((folder / "site" / "data" / "players.json").read_text())["players"]
    assert len(players) == 60 and players[0][4] + players[0][5] >= players[-1][4] + players[-1][5]


def test_from_the_forecast_to_the_result(refresh):
    state, run, folder, _ = refresh
    first = {x["mid"]: x for x in run()["matches"]}
    state["now"] += timedelta(hours=15)                                            # the match has begun, its prices are gone
    odds.read_all = lambda at, ahead: ({}, {})
    page = run()
    by = {x["mid"]: x for x in page["matches"]}
    assert by[91]["state"] == "in" and by[91]["model"] == first[91]["model"] and by[91]["odds"] == [] and by[93]["state"] == "pre"
    m = state["m"]
    k = m.mid == 91
    m.loc[k, ["done", "y", "g1", "g2", "s1", "s2", "score", "status"]] = [1, 1, 12, 5, 2, 0, "6-2 6-3", "PC"]
    state["now"] += timedelta(hours=3)
    page = run()
    x = next(x for x in page["matches"] if x["mid"] == 91)
    assert x["state"] == "post" and x["result"] == 1 and x["score"] == "6-2 6-3" and x["detail"]
    pick = next((p for p in page["history"] if p["mid"] == 91), None)
    assert pick is None or pick["status"] == ("won" if pick["side"] == 1 else "lost")
    assert page["record"]["matches"] == 1 and len(list((folder / "data" / "matches").glob("*.csv"))) == 1


def test_a_shrunken_archive_stops_the_refresh(refresh, monkeypatch):
    _, run, _, _ = refresh
    monkeypatch.setattr(build, "FEWER", 0.99)
    with pytest.raises(archive.ArchiveError):
        run()
