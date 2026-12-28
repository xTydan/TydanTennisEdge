"""What the page tells about players: rating, balance, last matches, serve and return, earlier meetings."""
from __future__ import annotations

from typing import Any

import pandas as pd

from .archive import CLAY, HARD
from .common import clean, day_date

SURFACE = {0: "twarda", 1: "twarda w hali", 2: "mączka", 3: "trawa", 4: "dywan"}
MIX = {"n250": 0.5, "n500": 0.5}                 # the two fits that say most
POINTS = 512                                     # one unit of strength in points of an Elo-like scale (400 points = 10 to 1)
AVERAGE = 1500


def points(strength: Any) -> Any:
    return AVERAGE + POINTS * strength


def questions(ids: list[tuple[int, int]], today: int, columns: pd.Index) -> pd.DataFrame:
    """Empty matches of today, two players of one sex each, on clay and on hard courts: the ratings of these rows are the present
    ratings of the players."""
    rows = []
    for women in (0, 1):
        who = [i for i, w in ids if w == women]
        for surf in (CLAY, HARD):
            rows += [dict(mid=-len(rows) - 1 - women * 1_000_000, p1=a, p2=b, women=women, surf=surf) for a, b in zip(who[::2], who[1::2])]
    q = pd.DataFrame(rows).reindex(columns=columns)
    fill = dict(day=today, start_day=today, level=15, q=0, ro=0, done=0, wo=0, ret=0, y=0, g1=0, g2=0, s1=0, s2=0, ties=0, short=0)
    return q.assign(**fill)


def present(q: pd.DataFrame, s: pd.DataFrame) -> dict[int, dict[str, float]]:
    """Ratings from the answers to `questions`: number -> hard, clay, overall."""
    out: dict[int, dict[str, float]] = {}
    for side in ("1", "2"):
        v = sum(w * s[f"{n}_{side}"].to_numpy(float) for n, w in MIX.items())
        for pid, surf, x in zip(q["p" + side], q.surf, v):
            out.setdefault(int(pid), {})["clay" if surf == CLAY else "hard"] = float(points(x))
    for r in out.values():
        r["all"] = (r["clay"] + r["hard"]) / 2
    return out


class Careers:
    """Finished matches of the players somebody asks about."""

    def __init__(self, m: pd.DataFrame, ids: set[int], names: dict[int, str], nations: dict[int, str], today: int) -> None:
        x = m[(m.done == 1) & (m.p1.isin(ids) | m.p2.isin(ids))]
        self.names, self.nations, self.today = names, nations, today
        cols = ["mid", "day", "event", "level", "surf", "round_name", "score", "ret", "wo", "women"]
        one = x[cols].assign(pid=x.p1, opp=x.p2, won=x.y, sp=x.sp1, sw=x.sw1, rp=x.sp2, rw=x.sp2 - x.sw2, games=x.g1 + x.g2)
        two = x[cols].assign(pid=x.p2, opp=x.p1, won=1 - x.y, sp=x.sp2, sw=x.sw2, rp=x.sp1, rw=x.sp1 - x.sw1, games=x.g1 + x.g2)
        both = pd.concat([one, two], ignore_index=True)
        self.of = {int(p): g for p, g in both[both.pid.isin(ids)].sort_values(["day", "mid"], kind="stable").groupby("pid")}

    def about(self, pid: int, surf: int, last: int = 10) -> dict[str, Any]:
        g = self.of.get(pid)
        out: dict[str, Any] = dict(pid=pid, name=self.names.get(pid, "?"), nation=self.nations.get(pid) or "")
        if g is None:
            return out | dict(year=[0, 0], surface=[0, 0], matches=0, last=[], rest=None, week=0)
        g = g[g.wo == 0]
        year = g[g.day > self.today - 365]
        same = year[year.surf.isin([HARD, 1] if surf in (HARD, 1) else [surf])]
        served, returned = year[year.sp > 0], year[year.rp > 0]
        out |= dict(year=[int(year.won.sum()), int((1 - year.won).sum())], surface=[int(same.won.sum()), int((1 - same.won).sum())], matches=int(len(g)),
                    rest=int(self.today - g.day.iloc[-1]) if len(g) else None, week=int(g[g.day > self.today - 7].games.sum()),
                    serve=clean(served.sw.sum() / served.sp.sum(), 3) if served.sp.sum() > 200 else None, ret=clean(returned.rw.sum() / returned.rp.sum(), 3) if returned.rp.sum() > 200 else None,
                    last=[[day_date(r.day), int(r.won), self.names.get(int(r.opp), "?"), str(r.score or ""), str(r.event or ""), int(r.surf), int(r.ret)] for r in g.tail(last).iloc[::-1].itertuples()])
        return out

    def meetings(self, a: int, b: int) -> list[list[Any]]:
        g = self.of.get(a)
        if g is None:
            return []
        g = g[(g.opp == b) & (g.wo == 0)]
        return [[day_date(r.day), int(r.won), str(r.score or ""), str(r.event or ""), int(r.surf)] for r in g.iloc[::-1].itertuples()][:10]


def table(ratings: dict[int, dict[str, float]], m: pd.DataFrame, women: dict[int, int], names: dict[int, str], nations: dict[int, str], today: int) -> list[list[Any]]:
    """All players with a match in the last year for the search on the page: number, name, nation, woman, hard, clay, wins,
    losses, day of the last match."""
    x = m[(m.done == 1) & (m.wo == 0) & (m.day > today - 365)]
    wins = pd.concat([x.p1[x.y == 1], x.p2[x.y == 0]]).value_counts()
    all_ = pd.concat([x.p1, x.p2]).value_counts()
    last = pd.concat([pd.Series(x.day.to_numpy(), x.p1), pd.Series(x.day.to_numpy(), x.p2)]).groupby(level=0).max()
    out = []
    for pid, n in all_.items():
        r = ratings.get(int(pid))
        if r:
            w = int(wins.get(pid, 0))
            out.append([int(pid), names.get(int(pid), "?"), nations.get(int(pid)) or "", women[int(pid)], round(r["hard"]), round(r["clay"]), w, int(n) - w, day_date(last[pid])])
    return sorted(out, key=lambda r: -(r[4] + r[5]))
