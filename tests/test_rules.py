"""Fair chance, value, stake; the same rules in the browser; the record of forecasts and picks."""
import csv
import json
import math
import random
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from tennisedge import journal, market as mk

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 28, 18, 0, tzinfo=timezone.utc)
W = dict(pin_slope=1.09, mar_slope=1.22, both=[0.50, 0.39, 0.12], sharp=[0.53, 0.49], soft=[0.67, 0.37])
PL = {"superbet", "etoto"}
RULES = dict(min_ev=mk.MIN_EV, min_ev_tax=mk.MIN_EV_TAX, min_odds=mk.MIN_ODDS, max_odds=mk.MAX_ODDS, min_chance=mk.MIN_CHANCE, kelly=mk.KELLY, stake=list(mk.STAKE), day=mk.DAY)


def match(model=0.6, **books):
    return dict(mid=1, model=model, state="pre", new=[False, False], odds=[dict(book=b, k1=k[0], k2=k[1]) for b, k in books.items()])


def test_weights_move_with_time():
    early, middle, late = (mk.at_hour(W, h) for h in (30, mk.MIDDLE_HOURS, 0.5))
    for case in ("both", "sharp", "soft"):
        assert middle[case] == pytest.approx(W[case]) and sum(late[case]) == pytest.approx(sum(W[case]))
        assert early[case][0] == pytest.approx(mk.EARLY[0]) and sum(early[case][1:]) == pytest.approx(mk.EARLY[1])
        path = [mk.at_hour(W, h)[case] for h in (1, 1.5, 2, 3, 5, 8, 12)]
        assert all(a[0] < b[0] and sum(a[1:]) > sum(b[1:]) for a, b in zip(path, path[1:]))                       # the closer the start, the more the market counts
    assert early["both"][1] / early["both"][2] == pytest.approx(W["both"][1] / W["both"][2])
    assert mk.at_hour(W, None) == early and mk.at_hour(W | dict(soft=[0.9, 0.2]), 30)["soft"] == [0.9, 0.2]     # never less than learned


def test_mix_uses_what_is_there():
    nan = float("nan")
    z = mk.mix([1, 1, 1, 1], [0.5, 0.5, nan, nan], [0.2, nan, 0.2, nan], W)
    assert z[0] == pytest.approx(0.5 + 0.195 + 0.024) and z[1] == pytest.approx(0.53 + 0.245) and z[2] == pytest.approx(0.67 + 0.074) and math.isnan(z[3])


def test_learned_weights_find_the_better_source():
    rng = np.random.default_rng(1)
    truth = rng.normal(0, 1.2, 20000)
    y = (rng.random(20000) < 1 / (1 + np.exp(-truth))).astype(float)
    good, poor = truth + rng.normal(0, 0.2, 20000), truth + rng.normal(0, 1.5, 20000)
    w = mk.mix_weights(good, poor, poor, y)
    assert w["sharp"][0] > 0.7 > 0.25 > w["sharp"][1] >= 0


def test_value_is_judged_on_the_fair_chance_at_the_best_polish_price():
    x = match(0.70, superbet=(1.95, 1.75), etoto=(2.00, 1.70), pinnacle=(1.80, 2.05))
    p = mk.judge(x, W, 20, PL)
    assert p["side"] == 1 and p["book"] == "etoto" and p["odds"] == 2.0
    assert x["market"] < x["fair"] < 0.70 and p["ev"] == pytest.approx(x["fair"] * 2 - 1, abs=2e-4) and p["ev_tax"] == pytest.approx(x["fair"] * 2 * 0.88 - 1, abs=2e-4)
    assert (x["best1"], x["best2"], x["sharp1"]) == (2.0, 1.75, 1.80)
    assert p["limit"] == pytest.approx(1.12 / x["fair"], abs=0.01) and p["limit_tax"] == pytest.approx(1.05 / x["fair"] / 0.88, abs=0.01)


def test_no_pick_without_a_reason():
    assert mk.judge(match(0.55, superbet=(1.80, 1.90)), W, 20, PL) is None                     # the margin eats a small advantage
    assert mk.judge(match(0.9, pinnacle=(1.8, 2.05)), W, 20, PL) is None                       # nobody in Poland offers it
    assert mk.judge(match(0.5), W, 20, PL) is None
    long = match(0.40, superbet=(6.0, 1.08))
    assert mk.judge(long, W, 20, PL) is None and long["fair"] * 6 > 1.12                        # odds above the limit


def test_twelve_percent_without_tax_and_five_after_it():
    small, enough, much = (mk.judge(match(0.5, superbet=(k, 1.5)), dict(W, soft=[1.0, 1e-6]), mk.MIDDLE_HOURS, PL) for k in (2.22, 2.26, 2.42))
    assert small is None and enough["ev"] == pytest.approx(0.13) and not enough["taxed"] and enough["units_tax"] == 0
    assert much["taxed"] and much["ev_tax"] == pytest.approx(0.0648)
    assert mk.good(0.06, 2.0, 0.5, mk.TAX) and not mk.good(0.06, 2.0, 0.5)


def test_only_the_surer_side():
    plain = dict(W, soft=[1.0, 1e-6])
    assert mk.judge(match(0.38, superbet=(3.20, 1.30)), plain, mk.MIDDLE_HOURS, PL) is None                  # 22% of value, but it comes in twice in five times at best
    assert mk.judge(match(0.41, superbet=(3.20, 1.30)), plain, mk.MIDDLE_HOURS, PL)["side"] == 1


def test_a_pick_on_a_big_tour_waits_for_pinnacle():
    early, later = match(0.60, superbet=(2.3, 1.62)), match(0.60, superbet=(2.3, 1.62), pinnacle=(2.0, 1.86))
    assert mk.judge(early, W, 20, PL, "WTA") is None and early["wait"] and early["fair"] > 0.45 and mk.judge(dict(early), W, 20, PL)["side"] == 1
    assert mk.judge(later, W, 20, PL, "WTA")["side"] == 1 and not later["wait"]


def test_big_tours_trust_the_bookmakers_more():
    fair = {}
    for tour in ("ITF", "CHALLENGER", "WTA", "ATP"):
        x = match(0.60, pinnacle=(2.2, 1.7), superbet=(2.3, 1.62))
        mk.judge(x, W, 20, PL, tour)
        fair[tour] = x["fair"]
    assert fair["ITF"] > fair["WTA"] > fair["CHALLENGER"] > fair["ATP"] > 0.43
    assert mk.at_hour(W, 20, "ATP") == mk.at_hour(W, 3, "ATP") and mk.at_hour(W, 20) != mk.at_hour(W, 3)       # no more trust long before the start
    assert mk.at_hour(W, 1, "ATP")["sharp"][0] < mk.TOURS["ATP"]["sharp"][0] and mk.at_hour(W, 20, "OTHER")["both"] == pytest.approx(W["both"])


def test_the_other_side_is_the_mirror():
    a, b = match(0.35, superbet=(1.60, 2.30), pinnacle=(1.7, 2.2)), match(0.65, superbet=(2.30, 1.60), pinnacle=(2.2, 1.7))
    p, q = mk.judge(a, W, 5, PL), mk.judge(b, W, 5, PL)
    assert p["side"] == 2 and q["side"] == 1 and p["ev"] == pytest.approx(q["ev"], abs=1e-3) and a["fair"] == pytest.approx(1 - b["fair"], abs=1e-3)


def test_stake_is_an_eighth_of_kelly_and_a_day_has_a_budget():
    assert mk.stake(0.56, 2.0) == pytest.approx(1.5) and mk.stake(0.95, 2.0) == 2.0 and mk.stake(0.505, 2.0) == 0.5 and mk.stake(0.9, 1.1, 0.12) == 0.0
    picks = [dict(units=3.0, units_tax=0.0, d=1) for _ in range(10)] + [dict(units=2.0, units_tax=1.0, d=2)]
    mk.share_out(picks, lambda x: x["d"])
    assert sum(x["units"] for x in picks[:10]) == pytest.approx(mk.DAY) and picks[-1]["units"] == 2.0 and picks[-1]["units_tax"] == 1.0 and picks[0]["units_tax"] == 0.0


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_browser_judges_like_the_server(tmp_path):
    rng, cases, want = random.Random(5), [], []
    for i in range(300):
        books = {}
        for b in ("superbet", "etoto", "pinnacle"):
            if rng.random() < 0.75:
                p = min(0.95, max(0.05, rng.gauss(0.5, 0.2)))
                books[b] = (round(1 / (p * 1.08), 2), round(1 / ((1 - p) * 1.08), 2))
        x = match(round(rng.uniform(0.05, 0.95), 4), **{b: k for b, k in books.items() if min(k) > 1}) | dict(mid=i)
        p = mk.judge(x, W, rng.uniform(0, 30), PL, rng.choice(("ITF", "ITF", "ATP", "WTA")))
        cases.append(x)
        want.append([p and [p["side"], p["book"], p["odds"], p["ev"], p["units"]], p and p["taxed"] and [p["side"], p["book"], p["odds"], p["ev_tax"], p["units_tax"]] or None])
    (tmp_path / "cases.json").write_text(json.dumps([cases, RULES]))
    code = f"""const R=require({json.dumps(str(ROOT / 'web' / 'rules.js'))}),[c,r]=require({json.dumps(str(tmp_path / 'cases.json'))});
      const short=p=>p&&[p.side,p.book,p.odds,p.ev,p.units];console.log(JSON.stringify(c.map(m=>[0,{mk.TAX}].map(t=>short(R.pick(m,['superbet','etoto'],t,r))))))"""
    got = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert sum(w[0] is not None for w in want) > 60 and sum(w[1] is not None for w in want) > 20
    for a, b in zip(got, want):
        for x, y in zip(a, b):
            assert (x is None) == (y is None), (a, b)
            if x:
                assert x[:3] == y[:3] and x[3] == pytest.approx(y[3], abs=3e-4) and x[4] == pytest.approx(y[4], abs=0.11)


# ---------------------------------------------------------------- the record
def shown(**changes):
    base = dict(mid=5, event="M15 Town", women=0, level=15, surf=2, q=0, round="finał", p1=1, p2=2, name1="A", name2="B", starts="2026-12-29T10:00:00Z", model=0.62, market=0.50, fair=0.57, sharp1=1.9, sharp2=1.9, best1=2.1, best2=1.7,
                odds=[dict(book="superbet", k1=2.1, k2=1.7)])
    return base | changes


PICK = dict(mid=5, side=1, book="superbet", odds=2.1, fair=0.57, model=0.62, market=0.50, ev=0.197, ev_tax=0.053, taxed=True, units=2.0, units_tax=0.5)


def test_a_pick_counts_at_the_price_of_its_first_appearance(tmp_path):
    j = journal.load(tmp_path / "none.json")
    journal.record(j, shown(), PICK, NOW)
    journal.record(j, shown(model=0.60, market=0.55, odds=[dict(book="superbet", k1=1.85, k2=1.9)]), None, NOW + timedelta(hours=3))        # the price is gone, the pick stays
    x, = j["picks"]
    assert x["odds"] == 2.1 and x["last"] == 1.85 and x["end"] == 0.55 and x["live"] is False
    assert j["matches"]["5"]["model"] == 0.60 and j["matches"]["5"]["seen"] == "2026-12-28T18:00:00Z"
    n = journal.grade(j, {5: dict(p1=2, y=0, wo=0, ret=0, score="6-4 6-4")}, NOW + timedelta(days=1), tmp_path / "m")          # the players are listed the other way round now
    assert n == 1 and x["status"] == "won" and x["profit"] == 1.1 and x["profit_tax"] == pytest.approx(2.1 * 0.88 - 1, abs=1e-3) and x["closing"] == pytest.approx(2.1 * 0.55 - 1, abs=1e-4)
    rows = list(csv.DictReader((tmp_path / "m" / "2026-12.csv").open(encoding="utf-8")))
    assert len(rows) == 1 and rows[0]["result"] == "1" and rows[0]["model"] == "0.6" and rows[0]["mid"] == "5"
    s = journal.summary(tmp_path / "m")
    assert s["matches"] == 1 and s["accuracy"] == 1 and s["priced"]["model"] == pytest.approx(-math.log(0.60), abs=1e-3)
    (day, v), = s["days"].items()                                     # the same numbers by the day of the match, for the filter in History
    assert day == "2026-12-29" and v[:2] == [1, 1] and v[3] == 1 and v[2] == v[4] == pytest.approx(-math.log(0.60), abs=1e-3)


def test_a_match_after_midnight_in_poland_belongs_to_the_new_day(tmp_path):
    j = journal.load(tmp_path / "none.json")
    journal.record(j, shown(starts="2026-12-29T23:30:00Z"), None, NOW)
    journal.grade(j, {5: dict(p1=2, y=0, wo=0, ret=0, score="6-4 6-4")}, NOW + timedelta(days=2), tmp_path / "m")
    assert list(journal.summary(tmp_path / "m")["days"]) == ["2026-12-30"]


def test_a_pick_that_pays_after_tax_only_later_gets_that_price_there(tmp_path):
    j = journal.load(tmp_path / "none.json")
    journal.record(j, shown(), PICK | dict(odds=1.9, ev=0.083, ev_tax=-0.047, taxed=False, units=1.5, units_tax=0.0), NOW)
    better = PICK | dict(odds=2.2, book="betfan", ev=0.254, ev_tax=0.104, taxed=True, units=3.0, units_tax=1.2)
    journal.record(j, shown(market=0.52), better, NOW + timedelta(hours=2))
    journal.record(j, shown(market=0.54), better | dict(odds=2.4), NOW + timedelta(hours=4))
    x, = j["picks"]
    assert (x["odds"], x["units"], x["odds_tax"], x["book_tax"], x["units_tax"], x["at_tax"]) == (1.9, 1.5, 2.2, "betfan", 1.2, "2026-12-28T20:00:00Z")
    journal.grade(j, {5: dict(p1=1, y=1, wo=0, ret=0, score="6-4 6-4")}, NOW + timedelta(days=1), tmp_path / "m")
    assert x["profit"] == 0.9 and x["profit_tax"] == pytest.approx(2.2 * 0.88 - 1, abs=1e-3)
    assert x["closing"] == pytest.approx(1.9 * 0.54 - 1, abs=1e-4) and x["closing_tax"] == pytest.approx(2.2 * 0.54 - 1, abs=1e-4)


def test_walkovers_and_matches_that_never_were(tmp_path):
    j = journal.load(tmp_path / "none.json")
    journal.record(j, shown(), PICK, NOW)
    journal.record(j, shown(mid=6), PICK | dict(mid=6), NOW)
    journal.grade(j, {5: dict(p1=1, y=1, wo=1, ret=0, score="")}, NOW + timedelta(days=2), tmp_path / "m")
    assert [x["status"] for x in j["picks"]] == ["void", "pending"] and j["picks"][0]["profit"] == 0
    journal.grade(j, {}, NOW + timedelta(days=11), tmp_path / "m")
    assert j["picks"][1]["status"] == "void" and not (tmp_path / "m").exists()
    journal.grade(j, {}, NOW + timedelta(days=30), tmp_path / "m")
    assert not j["matches"] and len(j["picks"]) == 2                                            # old matches leave the journal, picks never do


@pytest.mark.parametrize("side", [1, 2])
def test_retirement_gives_the_stake_back(tmp_path, side):
    j = journal.load(tmp_path / "none.json")
    journal.record(j, shown(), PICK | dict(side=side), NOW)
    journal.grade(j, {5: dict(p1=1, y=1, wo=0, ret=1, score="6-3 1-0")}, NOW + timedelta(days=1), tmp_path / "m")
    x, = j["picks"]
    assert (x["status"], x["profit"], x["profit_tax"], x["ret"], x["score"]) == ("void", 0.0, 0.0, 1, "6-3 1-0")
    x.update(status="lost", profit=-1.0, profit_tax=-1.0)                                       # as it was graded before
    journal.grade(j, {}, NOW + timedelta(days=1), tmp_path / "m")
    assert (x["status"], x["profit"], x["profit_tax"]) == ("void", 0.0, 0.0)


def test_lost_pick(tmp_path):
    j = journal.load(tmp_path / "none.json")
    journal.record(j, shown(), PICK | dict(side=2, odds=1.7, market=0.5), NOW)
    journal.grade(j, {5: dict(p1=1, y=1, wo=0, ret=0, score="6-4 6-0")}, NOW + timedelta(days=1), tmp_path / "m")
    x, = j["picks"]
    assert (x["status"], x["profit"], x["profit_tax"], x["ret"]) == ("lost", -1.0, -1.0, 0) and x["closing"] is None        # no later price, no comparison


def test_the_newer_copy_of_the_record_wins(tmp_path):
    a, b = tmp_path / "repository", tmp_path / "cache"
    for folder, at in ((a, NOW), (b, NOW + timedelta(hours=2))):
        j = journal.load(folder / "journal.json")
        journal.record(j, shown(), None, at)
        journal.save(j, folder / "journal.json", at)
    (b / "matches").mkdir()
    (b / "matches" / "2026-12.csv").write_text("x\n")
    assert journal.take_newer(b, a, NOW + timedelta(hours=3)) is False                          # committed three hours ago
    assert journal.load(a / "journal.json")["at"] == "2026-12-28T20:00:00Z" and (a / "matches" / "2026-12.csv").exists()
    assert journal.take_newer(b, a, NOW + timedelta(hours=15)) is True
    assert journal.take_newer(tmp_path / "nothing", tmp_path / "new", NOW) is True
