"""Ratings, form, forecast and the tables of sets and games."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tennisedge import forecast as fc, ratings, score
from tennisedge.form import story, walk
from tests.world import matches

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def world():
    return matches()


def test_ratings_find_the_true_strength(world):
    m, strength = world
    last = m.day.max() - 30
    s = ratings.network(m, {}, last)
    k = (m.day >= last).to_numpy()
    gap = strength[m.p1[k] - 1] - strength[m.p2[k] - 1]
    found = (s.n1100_1 - s.n1100_2)[k]
    assert np.corrcoef(gap, found)[0, 1] > 0.95 and 0.7 < np.polyfit(gap, found, 1)[0] < 1.2
    assert np.corrcoef(gap, (s.m400_1 - s.m400_2)[k])[0, 1] > 0.9


def test_nothing_from_the_future_gets_into_a_forecast(world):
    m, _ = world
    cut = int(m.day.quantile(0.7))
    past = m[m.day <= cut].reset_index(drop=True)
    changed = m.copy()
    later = changed.day > cut
    changed.loc[later, "y"] = 1 - changed.loc[later, "y"]                       # another future
    changed.loc[later, ["g1", "g2"]] = changed.loc[later, ["g2", "g1"]].to_numpy()
    a, b, c = (fc.signals(x, {}, int(past.day.min()) + 200) for x in (past, m, changed))
    pd.testing.assert_frame_equal(a, b.iloc[:len(a)], check_exact=False, atol=2e-3)
    pd.testing.assert_frame_equal(b.iloc[:len(a)], c.iloc[:len(a)], check_exact=False, atol=1e-6)


def test_a_match_does_not_know_its_own_result(world):
    m, _ = world
    day = int(m.day.max())
    other = m.copy()
    k = other.day == day
    other.loc[k, "y"] = 1 - other.loc[k, "y"]
    other.loc[k, "done"] = 0
    a, b = fc.signals(m, {}, day), fc.signals(other, {}, day)
    pd.testing.assert_frame_equal(a[k], b[k], check_exact=False, atol=1e-6)


def test_one_day_alone_gives_the_same_as_the_walk_through_all_days(world):
    m, _ = world
    day = int(m.day.max())
    k = (m.day == day).to_numpy()
    a, b = ratings.network(m, {}, int(m.day.min()) + 250)[k], ratings.network(m, {}, day)[k]
    assert np.abs(a.to_numpy() - b.to_numpy()).max() < 5e-3


def test_form_counts_matches_and_rest(world):
    m, _ = world
    s = walk(m)
    p = 1
    mine = m[(m.p1 == p) | (m.p2 == p)]
    i, j = mine.index[-1], mine.index[-2]
    side = "_1" if m.p1[i] == p else "_2"
    assert s["n" + side][i] == len(mine) - 1 and s["rest" + side][i] == m.day[i] - m.day[j]
    assert s["g7" + side][i] == sum(mine.g1 + mine.g2) - sum((mine.g1 + mine.g2)[(mine.day < m.day[i] - 7) | (mine.index == i)])
    assert s.elo_1[0] == 1300 and s.n_1[0] == 0


def test_story_of_a_player(world):
    m, _ = world
    m = m.copy()
    p, mine = 1, m[(m.p1 == 1) | (m.p2 == 1)].index
    m.loc[mine[0], ["seed1", "entry1"]] = ["4", "2WC"]
    nation = {i: "POL" if i % 2 else "CZE" for i in range(1, 61)}
    s = story(m, np.full(len(m), np.nan), np.zeros(len(m)), nation)
    side = lambda i: "_1" if m.p1[i] == p else "_2"  # noqa: E731
    won = [int(m.y[i] == (m.p1[i] == p)) for i in mine]
    get = lambda f, n: s[f + side(mine[n])][mine[n]]  # noqa: E731
    assert get("career", 0) == 0 and get("career", -1) == m.day[mine[-1]] - m.day[mine[0]]
    lost = [m.day[i] for i, w in zip(mine[:-1], won[:-1]) if not w]
    assert get("lossdays", -1) == m.day[mine[-1]] - lost[-1]
    for n in range(1, len(mine)):
        same = m.key[mine[n]] == m.key[mine[n - 1]]
        assert (get("ev_m", n) > 0) == same and (get("streak", n) > 0) == bool(won[n - 1])
        assert not same or get("ev_g", n) >= m.g1[mine[n - 1]] + m.g2[mine[n - 1]]
    assert s.seed_1[mine[0]] == 0.25 and s.entry_1[mine[0]] == 1 and s.home_1[m.p1 == 1].all() and not s.home_1[m.p1 == 2].any()
    assert not s.travel_1.any() and s.newsurf_1.any()                                       # always the same country, clay and hard in turn


def test_newcomers_start_from_their_kind(world):
    m, _ = world
    m = m.copy()
    m["entry1"] = np.where(m.p1 <= 6, "WC", "DA")
    learned = ratings.learn_prior(m, {i: "POL" for i in range(1, 61)}, int(m.day.max()))
    start = ratings.priors(m, {i: "POL" for i in range(1, 61)}, learned)
    assert set(start) == set(m.p1) | set(m.p2) and all(abs(v) < 3 for v in start.values())
    json.dumps(learned)


def test_the_forecast_does_not_depend_on_who_is_listed_first(world):
    m, _ = world
    models = fc.Models(ROOT / "models")
    turned = m.copy()
    for a, b in (("p1", "p2"), ("g1", "g2"), ("s1", "s2"), ("sp1", "sp2"), ("sw1", "sw2"), ("pin1", "pin2"), ("seed1", "seed2"), ("entry1", "entry2")):
        turned[a], turned[b] = m[b], m[a]
    turned["y"] = 1 - m.y
    day = int(m.day.max()) - 40
    k = m.day >= day
    z, t = (fc.both_views(models.win, fc.signals(x, {}, day)[k], x[k]) for x in (m, turned))
    assert np.abs(z + t).max() < 0.02
    assert ((z > 0) == (m.y[k] == 1)).mean() > 0.65                             # and it knows something, even about an invented world


# ---------------------------------------------------------------- sets and games
def test_service_games_and_tie_breaks():
    assert score.hold(0.5) == pytest.approx(0.5) and score.hold(0.6) == pytest.approx(0.7357, abs=1e-4)
    assert score.tiebreak(0.6, 0.6, 7) == pytest.approx(0.5) and score.tiebreak(0.65, 0.6, 7) + score.tiebreak(0.6, 0.65, 7) == pytest.approx(1)
    assert score.tiebreak(0.65, 0.6, 10) > score.tiebreak(0.65, 0.6, 7) > 0.5
    assert score.one_set(0.63, 0.58).sum() == pytest.approx(1)


@pytest.mark.parametrize("p, level, spread, short", [(0.5, 0.58, 0.05, False), (0.82, 0.60, 0.05, False), (0.3, 0.53, 0.05, True), (0.97, 0.55, 0.05, False)])
def test_tables_agree_with_the_forecast(p, level, spread, short):
    t = score.match_tables(p, level, spread, short)
    n = np.arange(score.MOST)
    assert t["sets"].sum() == pytest.approx(1) and t["sets"][:2].sum() == pytest.approx(p, abs=1e-4)
    assert t["total"].sum() == pytest.approx(1) and t["margin"].sum() == pytest.approx(1)
    assert t["total"][:12].sum() == pytest.approx(0) and 16 < (t["total"] @ n) < 27
    assert (t["first"] > 0.5) == (p > 0.5) or p == 0.5
    back = score.match_tables(1 - p, level, spread, short)
    assert t["margin"] == pytest.approx(back["margin"][::-1], abs=1e-6) and t["sets"] == pytest.approx(back["sets"][::-1], abs=1e-6)


def test_who_plays_a_match_tie_break():
    assert score.short_format(1, 0, 15) and score.short_format(1, 1, 35) and not score.short_format(0, 0, 15) and not score.short_format(1, 1, 75) and not score.short_format(1, 0, 90)
