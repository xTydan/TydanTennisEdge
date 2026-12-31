"""What a player brings into a match besides his strength: a quick rating, form, experience, rest and tiredness.

One walk through all matches, oldest first. Every value is what was known before the match, so the same code serves the
training and tonight's forecast: a coming match reads the state and changes nothing.
"""
from __future__ import annotations

import numba as nb
import numpy as np
import pandas as pd

from .archive import CLAY, GRASS

FIELDS = ("elo", "elos", "n", "n30", "n90", "n365", "rest", "g2", "g7", "hurt", "fast", "slow", "mfast", "mslow", "ns", "lv", "serve")
# points won by the server in an average ITF match: hard, indoor, clay, grass, carpet; men and women
SERVE = np.array([[0.593, 0.608, 0.574, 0.629, 0.636], [0.536, 0.555, 0.521, 0.567, 0.549]])
SHARP = 1.35                                     # the quick rating's points are worth a bit more than in chess
MEMORY = 400                                     # matches kept per player
# how a player got into the draw: directly, wild card, qualifier, lucky loser or alternate, junior, special exempt, protected or special ranking
ENTRY = {"DA": 0, "WC": 1, "Q": 2, "LL": 3, "ALT": 3, "A": 3, "JR": 4, "SE": 5, "PR": 6, "SR": 6, "IR": 7}


@nb.njit(cache=True, nogil=True)
def _walk(a, b, y, day, live, level, kind, ga, gb, short, ret, serve, start, players, fields):
    n = len(a)
    out = np.zeros((n, 2, fields), np.float32)
    elo, on = np.zeros(players), np.zeros((players, 3))
    count, count_on = np.zeros(players), np.zeros((players, 3))
    last, hurt, usual = np.full(players, -9999), np.full(players, -9999), np.zeros(players)
    fast, slow, mfast, mslow = np.zeros(players), np.zeros(players), np.zeros(players), np.zeros(players)
    style, seen = np.zeros(players), np.zeros(players)
    days, games, head = np.full((players, MEMORY), -9999), np.zeros((players, MEMORY), np.int32), np.zeros(players, np.int64)
    for i in range(n):
        d, s = day[i], kind[i]
        for side in range(2):
            p = a[i] if side == 0 else b[i]
            new = count[p] == 0
            n30 = n90 = n365 = g2 = g7 = 0
            for back in range(1, MEMORY + 1):
                if back > head[p]:
                    break
                k = (head[p] - back) % MEMORY
                ago = d - days[p, k]
                if ago > 365:
                    break
                n365 += 1
                n90 += ago <= 90
                n30 += ago <= 30
                if ago <= 7:
                    g7 += games[p, k]
                if ago <= 2:
                    g2 += games[p, k]
            o = out[i, side]
            o[0], o[1] = start[i] if new else elo[p], on[p, s]
            o[2], o[3], o[4], o[5] = count[p], n30, n90, n365
            o[6], o[7], o[8], o[9] = min(d - last[p], 1000), g2, g7, min(d - hurt[p], 1000)
            o[10], o[11], o[12], o[13] = fast[p], slow[p], mfast[p], mslow[p]
            o[14], o[15], o[16] = count_on[p, s], np.log(level[i]) if new else usual[p], style[p]
        if not live[i]:
            continue
        p, q = a[i], b[i]
        for r in (p, q):
            if count[r] == 0:
                elo[r], usual[r] = start[i], np.log(level[i])
        expected = 1 / (1 + 10 ** ((elo[q] - elo[p]) / 400 * SHARP))
        expected_on = 1 / (1 + 10 ** ((elo[q] + on[q, s] - elo[p] - on[p, s]) / 400 * SHARP))
        total = ga[i] + gb[i]
        share = (ga[i] - gb[i]) / total if total > 0 else 0.0
        if short[i]:
            share += 0.1 * (2 * y[i] - 1)
        score = 0.3 * y[i] + 0.7 * min(1.0, max(0.0, 0.5 + 1.3 * share))        # mostly how the games were shared, partly who won
        weight = 0.5 if ret[i] else 1.0
        for side in range(2):
            r, sign = (p, 1.0) if side == 0 else (q, -1.0)
            gain, gain_on, won = (score - expected) * sign, (score - expected_on) * sign, (y[i] - expected) * sign
            elo[r] += weight * max(25.0, 600 / (count[r] + 10) ** 0.6) * gain
            on[r, s] += weight * max(8.0, 150 / (count_on[r, s] + 8) ** 0.6) * gain_on
            fast[r] += 0.25 * (won - fast[r]); slow[r] += 0.08 * (won - slow[r])
            mfast[r] += 0.25 * (gain - mfast[r]); mslow[r] += 0.08 * (gain - mslow[r])
            count[r] += 1; count_on[r, s] += 1; last[r] = d
            usual[r] += 0.1 * (np.log(level[i]) - usual[r])
            k = head[r] % MEMORY
            days[r, k], games[r, k] = d, total
            head[r] += 1
        if np.isfinite(serve[i]):                                               # how much more the serve counted than usual
            left = serve[i] - style[p] - style[q]
            for r in (p, q):
                seen[r] += 1
                style[r] += left / 2 / (min(seen[r], 30.0) + 3)
        if ret[i]:
            hurt[q if y[i] == 1 else p] = d                                     # who gave up
    return out


STORY = ("career", "lossdays", "streak", "last_res", "last_share", "ev_m", "ev_g", "ev_res", "lastday_g", "n14", "surf60", "newsurf", "nat_n", "travel", "tour365", "wo_last")
SLOPE = 2.83                                     # one unit of strength of the network in log-odds of winning


@nb.njit(cache=True, nogil=True)
def _story(a, b, y, day, live, wo, event, nation, surf, tour, ga, gb, expected, players, fields):
    """What happened to a player lately and how old his career is. Same rules as _walk."""
    n = len(a)
    out = np.zeros((n, 2, fields), np.float32)
    first, last, lost = np.full(players, -9999), np.full(players, -9999), np.full(players, -9999)
    where, court, at = np.full(players, -1), np.full(players, -1), np.full(players, -1)
    run, run_games, run_gain = np.zeros(players), np.zeros(players), np.zeros(players)
    gain, share, streak, long, gone = np.zeros(players), np.zeros(players), np.zeros(players), np.zeros(players), np.zeros(players)
    days, courts = np.full((players, MEMORY), -9999), np.zeros((players, MEMORY), np.int64)
    lands, tours, head = np.zeros((players, MEMORY), np.int64), np.zeros((players, MEMORY), np.int64), np.zeros(players, np.int64)
    for i in range(n):
        d = day[i]
        for side in range(2):
            p = a[i] if side == 0 else b[i]
            n14 = surf60 = nat_n = tour365 = 0
            for back in range(1, MEMORY + 1):
                if back > head[p]:
                    break
                k = (head[p] - back) % MEMORY
                ago = d - days[p, k]
                if ago > 730:
                    break
                n14 += ago <= 14
                surf60 += ago <= 60 and courts[p, k] == surf[i]        # clay or not, like the ratings
                nat_n += lands[p, k] == nation[i]
                tour365 += ago <= 365 and tours[p, k] == 1
            o = out[i, side]
            o[0] = d - first[p] if first[p] > -9999 else 0                      # days since the first match in the archive: young players grow, old ones fade
            o[1], o[2], o[3], o[4] = min(d - lost[p], 1000), streak[p], gain[p], share[p]
            if at[p] == event[i]:                                               # earlier rounds of the same event, qualifying included
                o[5], o[6], o[7] = run[p], run_games[p], run_gain[p]
            o[8] = long[p] if d - last[p] <= 1 else 0.0
            o[9], o[10], o[11] = n14, surf60, court[p] >= 0 and court[p] != surf[i]
            o[12], o[13], o[14], o[15] = nat_n, where[p] >= 0 and where[p] != nation[i], tour365, gone[p]
        p, q = a[i], b[i]
        if wo[i]:
            gone[q if y[i] == 1 else p] = 1
        if not live[i]:
            continue
        total = ga[i] + gb[i]
        above = ((ga[i] - gb[i]) / total if total > 0 else 0.0) - 0.9 * (expected[i] - 0.5)
        for side in range(2):
            r, sign = (p, 1.0) if side == 0 else (q, -1.0)
            won = (y[i] == 1) == (side == 0)
            if first[r] == -9999:
                first[r] = d
            if at[r] != event[i]:
                at[r], run[r], run_games[r], run_gain[r] = event[i], 0, 0, 0
            run[r] += 1; run_games[r] += total; run_gain[r] += above * sign
            gain[r], share[r], long[r], gone[r] = (y[i] - expected[i]) * sign, above * sign, total, 0
            streak[r] = max(streak[r], 0) + 1 if won else min(streak[r], 0) - 1
            if not won:
                lost[r] = d
            last[r], where[r], court[r] = d, nation[i], surf[i]
            k = head[r] % MEMORY
            days[r, k], courts[r, k], lands[r, k], tours[r, k] = d, surf[i], nation[i], tour[i]
            head[r] += 1
    return out


def story(m: pd.DataFrame, gap: np.ndarray, elo_gap: np.ndarray, nation: dict[int, str]) -> pd.DataFrame:
    """Columns <field>_1 and <field>_2. gap: strength of p1 above p2 in the network, not a number before its first day; there
    the quick rating tells what was expected. Also how each player got into the draw: seed, wild card, qualifying, at home."""
    ids, inv = np.unique(np.r_[m.p1.to_numpy(), m.p2.to_numpy()], return_inverse=True)
    n = len(m)
    expected = np.where(np.isfinite(gap), 1 / (1 + np.exp(-SLOPE * np.nan_to_num(gap))), 1 / (1 + 10 ** (-elo_gap / 400 * SHARP)))
    out = _story(inv[:n].astype("int64"), inv[n:].astype("int64"), m.y.to_numpy(float), m.day.to_numpy("int64"), ((m.done == 1) & (m.wo == 0)).to_numpy(), ((m.done == 1) & (m.wo == 1)).to_numpy(),
                 pd.factorize(m.key)[0].astype("int64"), pd.factorize(m.nation)[0].astype("int64"), (m.surf == CLAY).to_numpy("int64"), (m.tour != "ITF").to_numpy("int64"), m.g1.to_numpy(float), m.g2.to_numpy(float),
                 expected, len(ids), len(STORY))
    x = {f"{f}_{s + 1}": out[:, s, i] for i, f in enumerate(STORY) for s in range(2)}
    for s in ("1", "2"):
        seed = pd.to_numeric(m["seed" + s], errors="coerce").to_numpy(float)
        x["seed_" + s] = np.where(seed > 0, 1 / np.maximum(np.nan_to_num(seed, nan=1.0), 1), 0.0)
        x["entry_" + s] = m["entry" + s].fillna("").astype(str).str.replace(r"^\d+", "", regex=True).str.strip().map(ENTRY).fillna(0).to_numpy(float)
        x["home_" + s] = (m["p" + s].map(nation).fillna("") == m.nation.fillna("-")).to_numpy(float)
    return pd.DataFrame(x).astype("float32")


def usual_serve(m: pd.DataFrame) -> np.ndarray:
    return SERVE[m.women.to_numpy(int), m.surf.to_numpy(int)]


def _serve_level(m: pd.DataFrame) -> np.ndarray:
    """Share of points won by the server in a match, compared with what is usual on this surface; not a number when unknown."""
    points = m.sp1.to_numpy(float) + m.sp2.to_numpy(float)
    with np.errstate(all="ignore"):
        share = (m.sw1.to_numpy(float) + m.sw2.to_numpy(float)) / points
    return np.where((points > 40) & (share > 0.3) & (share < 0.9), share - usual_serve(m), np.nan)


def walk(m: pd.DataFrame) -> pd.DataFrame:
    """Columns <field>_1 and <field>_2 for every match; m must be sorted by day."""
    ids, inv = np.unique(np.r_[m.p1.to_numpy(), m.p2.to_numpy()], return_inverse=True)
    n, level = len(m), m.level.to_numpy(float)
    start = np.interp(level, [10, 15, 25, 35, 60, 100, 250, 1000, 2000], [1300, 1300, 1400, 1430, 1500, 1600, 1700, 1750, 1750]) - np.where(m.q == 1, 120, 0)
    out = _walk(inv[:n].astype("int64"), inv[n:].astype("int64"), m.y.to_numpy(float), m.day.to_numpy("int64"), ((m.done == 1) & (m.wo == 0)).to_numpy(), level,
                np.select([m.surf == CLAY, m.surf == GRASS], [1, 2], 0).astype("int64"), m.g1.to_numpy("int64"), m.g2.to_numpy("int64"), m.short.to_numpy() == 1, m.ret.to_numpy() == 1,
                _serve_level(m), start, len(ids), len(FIELDS))
    return pd.DataFrame({f"{f}_{s + 1}": out[:, s, i] for i, f in enumerate(FIELDS) for s in range(2)})
