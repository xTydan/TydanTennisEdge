"""Strength of every player from the whole network of matches.

All matches of the last months are fitted at once: a player's strength is the number that best explains his games and points
against everybody he met, whose strengths are fitted at the same time. So a narrow loss to a strong player can raise a rating,
and a win over somebody who later turns out to be good counts for more. Newer matches weigh more (half the weight after
`half` days). Several fits with different memories run side by side; the forecast learns how much to trust each of them.

* "play" fits read games (three quarters of the information) and points won,
* "price" fits read what bookmakers thought of earlier matches of the players.

A player starts from a prior: what newcomers of his kind turned out to be worth (level of his first event, qualifying or main
draw, wild card, seed, nation). Clay and the other surfaces share one strength plus a personal clay preference.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import numba as nb
import numpy as np
import pandas as pd

from .archive import CLAY


@dataclass(frozen=True)
class Net:
    name: str
    half: int                    # days after which a match has lost half of its weight
    window: int                  # older matches are left out
    kind: str = "play"


NETS = (Net("n60", 60, 260), Net("n120", 120, 480), Net("n250", 250, 900), Net("n500", 500, 1600), Net("n1100", 1100, 2700), Net("m120", 120, 360, "price"), Net("m400", 400, 1200, "price"))
SLOPE = np.array([1.0, 0.30])                    # a point is less decisive than a game: the same gap moves its chance less
WEIGHT = np.array([0.18, 0.10])                  # information per game and per point; neighbours are not independent
RIDGE = {"play": (0.15, 30.0), "price": (0.20, 3.0)}       # pull towards the prior: strength, clay preference
PRICE_SCALE = 1.15                               # bookmakers' prices make favourites look weaker than they are
STEP = 0.5                                       # no strength moves more than this in one step


@nb.njit(fastmath=True, cache=True, nogil=True)
def _fit(a, b, day, won, of, slope, weight, price, has_price, clay, prior, n, half, window, ridge, ridge_clay, first, rounds, inner):
    """Strengths as they stand on the morning of every match day from `first` on. Returns for each match of these days the
    strengths and clay preferences of both players and how much is known about them. The fit of one day starts from the day
    before, so `rounds` = 1 is enough; the first day gets as many as it needs."""
    size, m = 2 * n, len(a)
    s = np.zeros(size)
    s[:n] = prior
    out = np.full((m, 6), np.nan)
    info, decay = np.empty(m), np.empty(m)
    r, d, z, q, diag, x = np.empty(size), np.empty(size), np.empty(size), np.empty(size), np.empty(size), np.empty(size)
    fade = np.log(2.0) / half
    old = i = 0
    started = False
    while i < m:
        j, today = i, day[i]
        while j < m and day[j] == today:
            j += 1
        if today < first:
            i = j
            continue
        while old < i and day[old] < today - window:
            old += 1
        for k in range(old, i):
            decay[k] = np.exp(-fade * (today - day[k]))
        for turn in range(rounds if started else 25):
            for p in range(n):
                r[p], diag[p] = -ridge * (s[p] - prior[p]), ridge
            for p in range(n, size):
                r[p], diag[p] = -ridge_clay * s[p], ridge_clay
            for k in range(old, i):
                u, v, c = a[k], b[k], clay[k]
                gap = s[u] - s[v] + c * (s[n + u] - s[n + v])
                g = h = 0.0
                for t in range(len(slope)):
                    if of[k, t] > 0:
                        p1 = 1 / (1 + np.exp(-slope[t] * gap))
                        g += weight[t] * slope[t] * (won[k, t] - of[k, t] * p1)
                        h += weight[t] * slope[t] ** 2 * of[k, t] * p1 * (1 - p1)
                if has_price[k]:
                    g += price[k] - gap
                    h += 1.0
                g, h = g * decay[k], h * decay[k]
                info[k] = h
                r[u] += g; r[v] -= g; r[n + u] += c * g; r[n + v] -= c * g
                diag[u] += h; diag[v] += h; diag[n + u] += h; diag[n + v] += h
            # conjugate gradients on the normal equations
            rz = 0.0
            for p in range(size):
                x[p], z[p] = 0.0, r[p] / diag[p]
                d[p] = z[p]
                rz += r[p] * z[p]
            begin = rz
            for _ in range(inner):
                for p in range(n):
                    q[p] = ridge * d[p]
                for p in range(n, size):
                    q[p] = ridge_clay * d[p]
                for k in range(old, i):
                    u, v, c = a[k], b[k], clay[k]
                    e = info[k] * (d[u] - d[v] + c * (d[n + u] - d[n + v]))
                    q[u] += e; q[v] -= e; q[n + u] += c * e; q[n + v] -= c * e
                dq = 0.0
                for p in range(size):
                    dq += d[p] * q[p]
                if dq <= 1e-14:
                    break
                step, nrz = rz / dq, 0.0
                for p in range(size):
                    x[p] += step * d[p]
                    r[p] -= step * q[p]
                    z[p] = r[p] / diag[p]
                    nrz += r[p] * z[p]
                if nrz < 1e-5 * begin:
                    break
                back, rz = nrz / rz, nrz
                for p in range(size):
                    d[p] = z[p] + back * d[p]
            most = 0.0
            for p in range(size):
                move = max(-0.5, min(0.5, x[p]))
                s[p] += move
                most = max(most, abs(move))
            if most < 1e-3:
                break
        started = True
        for k in range(i, j):
            u, v = a[k], b[k]
            out[k, 0], out[k, 1], out[k, 2], out[k, 3] = s[u], s[v], s[n + u], s[n + v]
            out[k, 4], out[k, 5] = diag[u] - ridge, diag[v] - ridge
        i = j
    return out


def mean_price(m: pd.DataFrame) -> np.ndarray:
    """Log-odds of p1 from earlier prices of one or two bookmakers without their margin."""
    parts = []
    for tag in ("pin", "mar"):
        k1, k2 = m[tag + "1"].to_numpy(float), m[tag + "2"].to_numpy(float)
        with np.errstate(all="ignore"):
            parts.append(np.where((k1 > 1) & (k2 > 1), np.log(k2 / k1), np.nan))
    both = np.vstack(parts)
    count = np.isfinite(both).sum(axis=0)
    return np.where(count > 0, np.nansum(both, axis=0) / np.maximum(count, 1), np.nan) * PRICE_SCALE


def evidence(m: pd.DataFrame) -> dict[str, np.ndarray]:
    """What the finished matches say: games and points won by p1, prices. A match without a result says nothing."""
    ok = ((m.done == 1) & (m.wo == 0)).to_numpy()
    y, short = m.y.to_numpy(float), m.short.to_numpy(float)
    g1, g2 = m.g1.to_numpy(float) + short * y, m.g2.to_numpy(float) + short * (1 - y)      # a match tie-break counts as one game
    p1 = m.sw1.to_numpy(float) + m.sp2.to_numpy(float) - m.sw2.to_numpy(float)
    points = m.sp1.to_numpy(float) + m.sp2.to_numpy(float)
    good = ok & np.isfinite(p1) & (points >= 20) & (p1 >= 0) & (p1 <= points)
    price = mean_price(m)
    return dict(won=np.c_[np.where(ok, g1, 0), np.where(good, p1, 0)], of=np.c_[np.where(ok, g1 + g2, 0), np.where(good, points, 0)],
                price=np.where(ok & np.isfinite(price), price, 0.0), has_price=ok & np.isfinite(price))


def network(m: pd.DataFrame, prior: dict[int, float], first: int, nets: tuple[Net, ...] = NETS, workers: int = 2) -> pd.DataFrame:
    """Ratings of both players before every match played on day `first` or later, for men and women separately. Columns
    <net>_1, <net>_2 (strength on the surface of the match) and <net>i_1, <net>i_2 (how much is known). m must be sorted by day."""
    e = evidence(m)
    clay = np.where(m.surf == CLAY, 1.0, -1.0)
    day = m.day.to_numpy("int64")
    out = {f"{n.name}{i}_{s}": np.full(len(m), np.nan) for n in nets for i in ("", "i") for s in (1, 2)}

    def one(job: tuple[int, Net]) -> None:
        women, net = job
        rows = np.flatnonzero((m.women == women).to_numpy())
        ids, inv = np.unique(np.r_[m.p1.to_numpy()[rows], m.p2.to_numpy()[rows]], return_inverse=True)
        k = len(rows)
        play = net.kind == "play"
        start = np.array([prior.get(int(i), 0.0) for i in ids]) if play else np.zeros(len(ids))
        none = np.zeros((k, 2))
        z = _fit(inv[:k].astype("int64"), inv[k:].astype("int64"), day[rows], e["won"][rows] if play else none, e["of"][rows] if play else none, SLOPE, WEIGHT,
                 e["price"][rows], e["has_price"][rows] & (not play), clay[rows], start, len(ids), float(net.half), net.window, *RIDGE[net.kind], first, 1, 60)
        out[net.name + "_1"][rows], out[net.name + "_2"][rows] = z[:, 0] + clay[rows] * z[:, 2], z[:, 1] + clay[rows] * z[:, 3]
        out[net.name + "i_1"][rows], out[net.name + "i_2"][rows] = np.log1p(np.maximum(z[:, 4], 0)), np.log1p(np.maximum(z[:, 5], 0))
    jobs = [(w, n) for n in sorted(nets, key=lambda n: -n.window) for w in (0, 1)]
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, jobs))
    return pd.DataFrame(out).astype("float32")


# ---------------------------------------------------------------- newcomers
def first_steps(m: pd.DataFrame, nation: dict[int, str]) -> pd.DataFrame:
    """How each player appeared for the first time: level of the event, qualifying, wild card, seed, at home."""
    both = pd.concat([pd.DataFrame(dict(pid=m["p" + s], level=m.level, q=m.q, wc=m["entry" + s].fillna("").astype(str).str.replace(r"^\d+", "", regex=True) == "WC", seed=pd.to_numeric(m["seed" + s], errors="coerce"),
                                        host=m.nation, women=m.women, tour=m.tour)) for s in ("1", "2")])
    x = both.sort_index(kind="stable").drop_duplicates("pid").set_index("pid")
    x["nation"] = [nation.get(int(i)) or "" for i in x.index]
    x["home"] = x.nation == x.host
    # in the qualifying draws of the tours the entry labels were written after the matches
    x["wc"] = x.wc & ~((x.tour != "ITF") & (x.q == 1))
    return x


def _describe(x: pd.DataFrame) -> np.ndarray:
    level = np.log(x.level.clip(10, 2000).to_numpy(float) / 15)
    q, wc, home, seeded = (x[c].to_numpy(float) for c in ("q", "wc", "home", "seed"))
    seeded = np.nan_to_num(seeded)
    return np.column_stack([np.ones(len(x)), level, level ** 2, q, q * level, wc, wc * q, wc * home, home, seeded > 0, np.where(seeded > 0, 1 / np.maximum(seeded, 1), 0)]).astype(float)


def learn_prior(m: pd.DataFrame, nation: dict[int, str], until: int) -> dict[str, Any]:
    """Fit on the matches before day `until`: what players who appeared in a certain way turned out to be worth, plus a cautious
    effect of the nation. Returns plain numbers for models/params.json."""
    steps, out = first_steps(m, nation), {}
    past = m[m.day < until]
    end = pd.DataFrame(dict(p1=[], p2=[]), dtype="int64")
    for women in (0, 1):
        w = past[past.women == women]
        ids = np.unique(np.r_[w.p1, w.p2])
        ids = ids[: len(ids) // 2 * 2]
        # one empty match per pair of players on the last day brings back the strengths of all of them
        end = pd.DataFrame({c: np.zeros(len(ids) // 2, dtype=w[c].dtype) if w[c].dtype.kind in "iuf" else None for c in w.columns}).assign(p1=ids[::2], p2=ids[1::2], day=until, women=women, surf=CLAY)
        full = pd.concat([w, end], ignore_index=True)
        z = network(full, {}, until, (Net("x", 400, 1200),)).iloc[len(w):]
        s, known = np.r_[z.x_1, z.x_2].astype(float), np.expm1(np.r_[z.xi_1, z.xi_2].astype(float))
        order = np.r_[ids[::2], ids[1::2]]
        ridge = RIDGE["play"][0]
        target = np.clip(s * (known + ridge) / np.maximum(known, 0.3), -3, 3)
        x = steps.loc[order]
        a, weight = _describe(x), known / (known + 1) * (known > 0.5)
        coef = np.linalg.solve(a.T @ (a * weight[:, None]) + np.eye(a.shape[1]), a.T @ (weight * target))
        rest = pd.DataFrame(dict(nation=x.nation.to_numpy(), w=weight, r=(target - a @ coef) * weight)).groupby("nation").sum()
        out[str(women)] = dict(coef=[round(float(c), 5) for c in coef], nation={k: round(float(v), 4) for k, v in (rest.r / (rest.w + 15)).items() if k and abs(v) > 0.01})
    return out


def priors(m: pd.DataFrame, nation: dict[int, str], learned: dict[str, Any]) -> dict[int, float]:
    steps, out = first_steps(m, nation), {}
    for women in (0, 1):
        x, p = steps[steps.women == women], learned[str(women)]
        v = _describe(x) @ np.array(p["coef"]) + np.array([p["nation"].get(n, 0.0) for n in x.nation])
        out |= dict(zip((int(i) for i in x.index), v))
    return out
