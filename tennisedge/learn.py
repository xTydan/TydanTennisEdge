"""Training and backtest: python -m tennisedge.learn

Everything is learned forward in time. The matches of a year are forecast only by a model that has seen nothing but earlier
years; the report is made of these forecasts, compared with bookmakers' prices for the same matches. At the end the same model
is fitted once more on all matches and saved to models/ for the live run.
"""
from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

from . import MODEL_VERSION, archive, forecast as fc, market, ratings, score
from .common import LOG, MODELS, NOW, PAST, clean, day_date, day_number, iso, read_json, utcnow, write_json
from .form import usual_serve

RATED_FROM = "2019-06-01"           # first day with ratings
PRIOR_UNTIL = "2020-01-01"          # newcomers of the years before teach what a first appearance is worth
LEARN_FROM = 2020                   # first year of training matches
TESTED_FROM = 2021                  # first year that is forecast by a model of earlier years
RECENT = 2                          # the newest years are also reported on their own
MARGIN = 0.10                       # what Polish bookmakers take on ITF matches, for the backtest of the betting rules
SEED = 7
PAR = dict(objective="binary", learning_rate=0.04, num_leaves=31, min_data_in_leaf=400, feature_fraction=0.5, bagging_fraction=0.7, bagging_freq=1,
           lambda_l2=10, verbosity=-1, seed=SEED, deterministic=True, force_row_wise=True)
ROUNDS = 500


def log_loss(p: np.ndarray, y: np.ndarray) -> float:
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def expit(z: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-z))


def scores(z: np.ndarray, y: np.ndarray) -> dict[str, Any]:
    p = expit(z)
    return dict(matches=len(y), accuracy=clean(((p > 0.5) == (y == 1)).mean()), log_loss=clean(log_loss(p, y)), brier=clean(((p - y) ** 2).mean()))


class Trainer:
    def __init__(self, workers: int = 2) -> None:
        m, players = archive.load()
        self.m, self.workers = m, workers
        nation = dict(zip(players.pid, players.nat))
        self.prior = ratings.learn_prior(m, nation, day_number(PRIOR_UNTIL))
        t = time.time()
        self.s = fc.signals(m, ratings.priors(m, nation, self.prior), day_number(RATED_FROM), workers, nation)
        LOG.info("Ratings and form of %s matches: %.0f s", len(m), time.time() - t)
        self.played = ((m.done == 1) & (m.wo == 0)).to_numpy()
        self.itf = (m.tour == "ITF").to_numpy()
        self.y = m.y.to_numpy(float)
        self.year = (pd.Timestamp("2017-01-01") + pd.to_timedelta(m.day, unit="D")).dt.year.to_numpy()
        self.last = int(self.year[self.played].max())

    # ------------------------------------------------------------ the winner
    def fit(self, rows: np.ndarray) -> lgb.Booster:
        s, m, y = self.s[rows], self.m[rows], self.y[rows]
        both = pd.concat([fc.view(s, m), fc.view(s, m, turned=True)], ignore_index=True)
        return lgb.train(PAR | dict(num_threads=self.workers), lgb.Dataset(both, np.r_[y, 1 - y], free_raw_data=True), ROUNDS)

    def walk_forward(self) -> np.ndarray:
        """Log-odds of p1 for the ITF matches of every tested year, by a model of the years before."""
        z = np.full(len(self.m), np.nan)
        pool = self.itf & self.played & (self.year >= LEARN_FROM)
        for year in range(TESTED_FROM, self.last + 1):
            rows = pool & (self.year == year)
            z[rows] = fc.both_views(self.fit(pool & (self.year < year)), self.s[rows], self.m[rows])
            LOG.info("%s: %s", year, scores(z[rows], self.y[rows]))
        self.model = self.fit(pool)
        return z

    # ------------------------------------------------------------ bookmakers
    def prices(self, tag: str) -> np.ndarray:
        """Log-odds of p1 in a bookmaker's price; the margin cancels out."""
        k1, k2 = self.m[tag + "1"].to_numpy(float), self.m[tag + "2"].to_numpy(float)
        with np.errstate(all="ignore"):
            return np.where((k1 > 1) & (k2 > 1), np.log(k2 / k1), np.nan)

    def sharpen(self, price: np.ndarray, rows: np.ndarray) -> float:
        """Bookmakers make outsiders too cheap; prices match the results best when their log-odds are stretched by this number."""
        k = rows & np.isfinite(price)
        return float(minimize_scalar(lambda c: log_loss(expit(c * price[k]), self.y[k]), bounds=(0.7, 2.0), method="bounded").x)

    def learn_market(self) -> None:
        """How to read prices and how to mix them with the model, for the live run (all tested years) and for the backtest (each
        year from the two before)."""
        self.raw = {t: self.prices(t) for t in ("pin", "mar")}
        base = self.itf & self.played
        self.market = {t: np.full(len(self.m), np.nan) for t in self.raw}
        self.fair = np.full(len(self.m), np.nan)
        self.weights: dict[int, Any] = {}
        for year in range(TESTED_FROM + 1, self.last + 2):
            before = base & (self.year < year) & (self.year >= max(TESTED_FROM, year - 3)) & np.isfinite(self.z)
            w: dict[str, Any] = {t + "_slope": round(self.sharpen(self.raw[t], before), 4) for t in self.raw}
            pin, mar = (self.raw[t] * w[t + "_slope"] for t in ("pin", "mar"))
            w |= market.mix_weights(self.z[before], pin[before], mar[before], self.y[before])
            self.weights[year] = w
            now = base & (self.year == year) & np.isfinite(self.z)
            for t, v in (("pin", pin), ("mar", mar)):
                self.market[t][now] = v[now]
            self.fair[now] = market.mix(self.z[now], pin[now], mar[now], w)
        self.live = self.weights[self.last + 1]

    # ------------------------------------------------------------ report
    def compare(self, rows: np.ndarray, tag: str) -> dict[str, Any] | None:
        k = rows & np.isfinite(self.market[tag]) & np.isfinite(self.fair)
        if k.sum() < 200:
            return None
        return dict(matches=int(k.sum()), model=scores(self.z[k], self.y[k]), market=scores(self.market[tag][k], self.y[k]), fair=scores(self.fair[k], self.y[k]))

    def report(self) -> dict[str, Any]:
        m, y, z = self.m, self.y, self.z
        ok = np.isfinite(z)
        new = ok & (self.year > self.last - RECENT)
        elo = (self.s.elo_1 - self.s.elo_2).to_numpy(float) * np.log(10) / 400 * 1.35
        p = expit(z)
        fav, won = np.maximum(p, 1 - p), np.where(p >= 0.5, y, 1 - y)
        out: dict[str, Any] = dict(
            years=[dict(year=int(v), **scores(z[ok & (self.year == v)], y[ok & (self.year == v)])) for v in range(TESTED_FROM, self.last + 1)],
            recent=dict(since=int(self.last - RECENT + 1), model=scores(z[new], y[new]), elo=scores(elo[new], y[new]), pinnacle=self.compare(new, "pin"), marathon=self.compare(new, "mar")),
            groups=[dict(name=name, **scores(z[new & g], y[new & g])) for name, g in self.groups()],
            calibration=[dict(range=f"{int(lo * 100)}-{int(lo * 100) + 10}%", matches=int(k.sum()), predicted=clean(fav[k].mean()), actual=clean(won[k].mean()))
                         for lo in (0.5, 0.6, 0.7, 0.8, 0.9) for k in [new & (fav >= lo) & (fav < lo + 0.1 + (lo == 0.9))] if k.sum() >= 50],
            bets=self.bets(), sets=self.sets(new))
        return out

    def groups(self) -> list[tuple[str, np.ndarray]]:
        m = self.m
        return [("Mężczyźni", (m.women == 0).to_numpy()), ("Kobiety", (m.women == 1).to_numpy()), ("Drabinka główna", (m.q == 0).to_numpy()), ("Kwalifikacje", (m.q == 1).to_numpy()),
                ("M15 i W15", (m.level == 15).to_numpy()), ("M25", ((m.level == 25) & (m.women == 0)).to_numpy()), ("W35 i wyżej", ((m.level >= 35) & (m.women == 1)).to_numpy())]

    def bets(self) -> list[dict[str, Any]]:
        """What the betting rules would have brought year by year, one bet per match, 1 unit. The archived prices come from
        Pinnacle and Marathonbet, where nobody in Poland can bet; so their average opinion is priced with a Polish margin."""
        out = []
        chance = np.full(len(self.m), 0.0)
        known = np.zeros(len(self.m))
        for price in self.raw.values():
            k = np.isfinite(price)
            chance[k] += expit(price[k])
            known += k
        with np.errstate(all="ignore"):
            q = chance / known
            k1, k2 = np.round(1 / (q * (1 + MARGIN)), 2), np.round(1 / ((1 - q) * (1 + MARGIN)), 2)
        ok = np.isfinite(self.fair) & (known > 0) & (k1 > 1) & (k2 > 1)
        p = expit(self.fair)
        for name, tax in (("bez podatku", 0.0), ("po podatku 12%", market.TAX)):
            e1, e2 = p * k1 * (1 - tax) - 1, (1 - p) * k2 * (1 - tax) - 1
            first = e1 >= e2
            ev, odds, win = np.where(first, e1, e2), np.where(first, k1, k2), np.where(first, self.y, 1 - self.y)
            pick = ok & market.good(ev, odds, np.where(first, p, 1 - p), tax) & (self.s[["n_1", "n_2"]].min(axis=1).to_numpy() >= market.MIN_MATCHES)
            for label, rows in [(str(v), pick & (self.year == v)) for v in range(TESTED_FROM + 1, self.last + 1)] + [("razem", pick)]:
                gain = np.where(win[rows] == 1, odds[rows] * (1 - tax) - 1, -1.0)
                if len(gain):
                    out.append(dict(tax=name, year=label, matches=int((ok & (self.year == int(label))).sum()) if label != "razem" else int(ok.sum()), bets=len(gain), won=clean((gain > 0).mean()), odds=clean(odds[rows].mean(), 2),
                                    expected=clean(ev[rows].mean()), roi=clean(gain.mean()), half=clean(1.96 * gain.std() / np.sqrt(len(gain)))))
        return out

    def sets(self, rows: np.ndarray) -> dict[str, Any]:
        """Sets and games against what really happened."""
        m = self.m
        k = np.flatnonzero(rows & (m.ret == 0).to_numpy())
        k = np.sort(np.random.default_rng(SEED).choice(k, min(20000, len(k)), replace=False))
        x = m.iloc[k]
        level = usual_serve(x) + self.s.serve_1.to_numpy(float)[k] + self.s.serve_2.to_numpy(float)[k]
        tables = [score.match_tables(p, lv, score.SPREAD[w], score.short_format(q, w, lvl)) for p, lv, w, q, lvl in zip(expit(self.z[k]), level, x.women, x.q, x.level)]
        straight = np.array([t["sets"][0] + t["sets"][3] for t in tables])
        total = np.array([t["total"] for t in tables])
        real = (x.g1 + x.g2 + x.short).to_numpy()
        two = (np.minimum(x.s1, x.s2) == 0).to_numpy()
        cum = total.cumsum(axis=1)
        return dict(matches=len(k), straight=dict(predicted=clean(straight.mean()), actual=clean(two.mean())), games=dict(predicted=clean((total @ np.arange(total.shape[1])).mean(), 2), actual=clean(real.mean(), 2)),
                    over=[dict(line=n + 0.5, predicted=clean(1 - cum[:, n].mean()), actual=clean((real > n).mean())) for n in (16, 18, 20, 22, 24)])

    # ------------------------------------------------------------ all together
    def run(self, out: Path) -> dict[str, Any]:
        t = time.time()
        self.z = self.walk_forward()
        self.learn_market()
        report = self.report()
        done = self.m[self.played]
        stamp = dict(model_version=MODEL_VERSION, trained_at=iso(utcnow()), last_match=day_date(done.day.max()), matches=int(len(done)), itf_matches=int((done.tour == "ITF").sum()),
                     first_season=int(self.year.min() if self.year.min() > 2016 else 2017), players=int(len(np.unique(np.r_[done.p1, done.p2]))))
        fc.save_booster(self.model, out / "win.txt.gz")
        write_json(out / "params.json", {**stamp, "market": self.live, "prior": self.prior}, indent=1)
        write_json(out / "report.json", {**stamp, **report}, indent=1)
        LOG.info("Training finished in %.0f s", time.time() - t)
        return report


def worse(new: dict[str, Any], old: dict[str, Any]) -> list[str]:
    """What got clearly worse against the present model on the years both were tested on."""
    before = {r["year"]: r["log_loss"] for r in old.get("years", [])}
    return [f"{r['year']}: log loss {r['log_loss']} instead of {before[r['year']]}" for r in new["years"][:-1] if r["year"] in before and r["log_loss"] > before[r["year"]] + 0.003]


def main() -> int:
    p = argparse.ArgumentParser(description="Train the Tennis EDGE model and write the backtest report.")
    p.add_argument("--out", type=Path, default=MODELS)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--compare", type=Path, help="folder of the present model: stop with an error when the new one tests worse")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    report = Trainer(args.workers).run(args.out)
    LOG.info("Newest years: %s", report["recent"])
    old = read_json(args.compare / "report.json") if args.compare else None
    if old and (bad := worse(report, old)):
        LOG.error("The new model tests worse, the present one stays: %s", "; ".join(bad))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
