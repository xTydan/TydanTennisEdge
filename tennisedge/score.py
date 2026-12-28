"""From the chance to win to sets and games.

A match is played out point by point: two chances to win a point on serve decide games, sets and the match. Their average says
how much the serve counts today (many holds, long sets), their gap is chosen so that the match comes out with the forecast
chance. Form of the day moves the gap a little for the whole match, which is why real matches end 2:0 more often than coins
would. All tables are for player 1 against player 2.
"""
from __future__ import annotations

import numba as nb
import numpy as np

NODES, NODE_WEIGHTS = np.polynomial.hermite_e.hermegauss(7)
NODE_WEIGHTS = NODE_WEIGHTS / NODE_WEIGHTS.sum()
MOST = 40                                        # more games than any best-of-three match has (7-6 7-6 7-6 = 39)


@nb.njit(cache=True)
def hold(p):
    """Chance to win a service game with chance p to win a point."""
    q = 1 - p
    return p ** 4 * (1 + 4 * q + 10 * q * q) + 20 * p ** 5 * q ** 3 / (1 - 2 * p * q)


@nb.njit(cache=True)
def tiebreak(p1, p2, to):
    """Chance of player 1 in a tie-break to 7 or 10 points; averaged over who serves first."""
    pair = p1 * (1 - p2) + (1 - p1) * p2
    even = p1 * (1 - p2) / pair
    total = 0.0
    for first in range(2):
        t = np.zeros((to + 1, to + 1))
        t[0, 0] = 1.0
        won = 0.0
        for i in range(to):
            for j in range(to):
                if t[i, j] == 0:
                    continue
                if i == to - 1 and j == to - 1:
                    won += t[i, j] * even
                    continue
                k = i + j
                one = (((k + 1) // 2) % 2 == 0) == (first == 0)
                p = p1 if one else 1 - p2
                if i + 1 == to:
                    won += t[i, j] * p
                else:
                    t[i + 1, j] += t[i, j] * p
                if j + 1 < to:
                    t[i, j + 1] += t[i, j] * (1 - p)
        total += won / 2
    return total


@nb.njit(cache=True)
def one_set(p1, p2):
    """Chances of the 14 scores of a set as a table [games of 1, games of 2]."""
    h1, h2, tb = hold(p1), hold(p2), tiebreak(p1, p2, 7)
    out = np.zeros((8, 8))
    for first in range(2):
        t = np.zeros((8, 8))
        t[0, 0] = 0.5
        for k in range(12):
            for i in range(max(0, k - 6), min(6, k) + 1):
                j = k - i
                if j > 6 or t[i, j] == 0 or (max(i, j) == 6 and abs(i - j) >= 2):
                    continue
                p = h1 if (k % 2 == 0) == (first == 0) else 1 - h2
                t[i + 1, j] += t[i, j] * p
                t[i, j + 1] += t[i, j] * (1 - p)
        for i in range(8):
            for j in range(8):
                if (max(i, j) == 6 and abs(i - j) >= 2) or (max(i, j) == 7 and min(i, j) == 5):
                    out[i, j] += t[i, j]
        out[7, 6] += t[6, 6] * tb
        out[6, 7] += t[6, 6] * (1 - tb)
    return out


@nb.njit(cache=True)
def win_chance(level, gap, short):
    """Chance to win a best-of-three match with serve level and gap of the day."""
    p1, p2 = min(0.97, max(0.05, level + gap)), min(0.97, max(0.05, level - gap))
    t = one_set(p1, p2)
    s = 0.0
    for i in range(8):
        for j in range(8):
            if i > j:
                s += t[i, j]
    last = tiebreak(p1, p2, 10) if short else s
    return s * s + 2 * s * (1 - s) * last


@nb.njit(cache=True)
def day_chance(level, gap, spread, short, nodes, weights):
    return sum([weights[k] * win_chance(level, gap + spread * nodes[k], short) for k in range(len(nodes))])


@nb.njit(cache=True)
def find_gap(p, level, spread, short, nodes, weights):
    """The gap with which player 1 wins the match with chance p."""
    lo, hi = -0.35, 0.35
    for _ in range(30):
        mid = (lo + hi) / 2
        if day_chance(level, mid, spread, short, nodes, weights) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


@nb.njit(cache=True)
def play(p, level, spread, short, nodes, weights):
    """Tables of a match: sets [2:0, 2:1, 1:2, 0:2], first set, total games [n], game margin [n + MOST]. A match tie-break
    counts as one game, the way bookmakers settle it."""
    gap = find_gap(p, level, spread, short, nodes, weights)
    sets, total, margin, first = np.zeros(4), np.zeros(MOST), np.zeros(2 * MOST + 1), 0.0
    for k in range(len(nodes)):
        g = gap + spread * nodes[k]
        p1, p2 = min(0.97, max(0.05, level + g)), min(0.97, max(0.05, level - g))
        t, w = one_set(p1, p2), weights[k]
        # games of two sets, kept apart by who won them
        both = np.zeros((3, 28, 27))                # sets won by 1; total games; margin + 13
        s = 0.0
        for i in range(8):
            for j in range(8):
                if t[i, j] == 0:
                    continue
                s += t[i, j] * (i > j)
                for u in range(8):
                    for v in range(8):
                        if t[u, v] > 0:
                            both[int(i > j) + int(u > v), i + j + u + v, i - j + u - v + 13] += t[i, j] * t[u, v]
        first += w * s
        last = tiebreak(p1, p2, 10) if short else s
        sets += w * np.array([s * s, 2 * s * (1 - s) * last, 2 * s * (1 - s) * (1 - last), (1 - s) ** 2])
        for a in range(28):
            for b in range(27):
                straight = both[0, a, b] + both[2, a, b]
                if straight > 0:
                    total[a] += w * straight
                    margin[b - 13 + MOST] += w * straight
                x = both[1, a, b]
                if x == 0:
                    continue
                if short:
                    total[a + 1] += w * x
                    margin[b - 13 + 1 + MOST] += w * x * last
                    margin[b - 13 - 1 + MOST] += w * x * (1 - last)
                else:
                    for i in range(8):
                        for j in range(8):
                            if t[i, j] > 0:
                                total[a + i + j] += w * x * t[i, j]
                                margin[b - 13 + i - j + MOST] += w * x * t[i, j]
    return sets, first, total, margin


def match_tables(p: float, level: float, spread: float, short: bool) -> dict[str, np.ndarray | float]:
    sets, first, total, margin = play(min(0.985, max(0.015, p)), level, spread, short, NODES, NODE_WEIGHTS)
    return dict(sets=sets, first=float(first), total=total, margin=margin)


SPREAD = (0.052, 0.050)                          # form of the day, men and women: found on 80,000 ITF matches of 2025-2026


def short_format(qualifying: int, women: int, level: int) -> bool:
    """Qualifying rounds of the smaller ITF events replace the third set by a tie-break to 10."""
    return bool(qualifying) and (level < 40 if women else level <= 25)
