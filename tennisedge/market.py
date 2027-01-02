"""Model against bookmakers: fair chance, value and stake.

* fair chance = the model mixed with the market on the log-odds scale. On ITF matches of 2022-2026 the mixture beat the model
  and both bookmakers. When they disagree a lot the market often knows something (an injury, a late change), so a pick rests on
  the fair chance, not on the model alone;
* the market is Pinnacle where it has a price, plus the average of the other bookmakers. The closer the start, the more it
  knows: in December 2026 the model was far better than Pinnacle's opening prices (log loss 0.476 against 0.491) and slightly
  worse than its closing ones (0.471), so the weights move with the hours that are left (see at_hour);
* on the big tours the bookmakers know more and the model, trained on ITF matches, less. So ATP, WTA and the challengers have
  weights of their own (TOURS), and there the model gains nothing with the hours before the start, which was only seen on ITF.
  A pick there waits for Pinnacle's price: 94% of the matches these weights were tested on had one;
* only the surer picks: both players have 30 matches in the archive (on 2024-2026 picks with fewer brought 19% a bet instead
  of 27%) and the fair chance is at least 40%. Long shots paid as well, but only one in three came in;
* value = fair chance x odds - 1. Polish bookmakers take 12% of every stake as tax, which is the same as odds x 0.88;
* a pick needs a value of 12%: on the archived prices of 2024-2026 those between 10% and 12% brought only 6%. After tax 5% is
  enough, because that already takes 19% before tax;
* together these rules leave 2 ITF picks a day instead of 6, of which 61% won instead of 53%, at 26% a bet instead of 20%;
* stake: an eighth of the Kelly fraction, 1 unit = 1% of the bankroll, between 0.5 and 2 units, about 8 units a day. With
  these stakes and rules the deepest fall on 2024-2026 was 12 units, with the former ones 39.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import minimize

from .common import clean, expit, logit

TAX = 0.12
MIN_EV, MIN_EV_TAX = 0.12, 0.05    # value needed for a pick, without tax and after tax
MIN_ODDS, MAX_ODDS = 1.25, 5.0
MIN_CHANCE = 0.40                  # fair chance of a pick
KELLY = 0.125
UNIT = 0.01
STAKE = (0.5, 2.0)
DAY = 8.0                          # units on all picks of one day
MIN_MATCHES = 30                   # no pick on a player with fewer matches in the archive: the bookmaker may know him, the model does not
# [model, Pinnacle, others] on the big tours, learned like the ITF weights on the matches of 2024-2026 with prices: 11 683 ATP, 17 302 WTA,
# 31 995 challengers. On ATP this left a quarter of the picks, and they brought 36% a bet instead of 10% (every year with the weights of the others)
TOURS = {"ATP": dict(both=[0.36, 0.6746, 0.0], sharp=[0.3579, 0.6743], soft=[0.6142, 0.4312]),
         "WTA": dict(both=[0.531, 0.465, 0.0], sharp=[0.5364, 0.4606], soft=[0.779, 0.2106]),
         "CHALLENGER": dict(both=[0.4855, 0.5393, 0.0], sharp=[0.4855, 0.5409], soft=[0.7484, 0.266])}


def _loss(z: np.ndarray, y: np.ndarray) -> float:
    return float(np.logaddexp(0, np.where(y == 1, -z, z)).mean())


def mix_weights(z: np.ndarray, sharp: np.ndarray, soft: np.ndarray, y: np.ndarray) -> dict[str, list[float]]:
    """Weights of [model, Pinnacle, others] for the three cases: both markets known, only one of them."""
    out = {}
    for name, cols, rows in (("both", [z, sharp, soft], np.isfinite(sharp) & np.isfinite(soft)), ("sharp", [z, sharp], np.isfinite(sharp)), ("soft", [z, soft], np.isfinite(soft))):
        x, t = np.column_stack(cols)[rows], y[rows]
        w = minimize(lambda c: _loss(x @ c, t), np.full(len(cols), 1 / len(cols)), method="L-BFGS-B", bounds=[(0, 2)] * len(cols)).x
        out[name] = [round(float(v), 4) for v in w]
    return out


def mix(z: Any, sharp: Any, soft: Any, w: dict[str, Any]) -> np.ndarray:
    """Fair log-odds; not a number where no bookmaker has a price."""
    z, sharp, soft = (np.asarray(v, float) for v in (z, sharp, soft))
    a, b = np.isfinite(sharp), np.isfinite(soft)
    s, t = np.nan_to_num(sharp), np.nan_to_num(soft)
    return np.where(a & b, w["both"][0] * z + w["both"][1] * s + w["both"][2] * t, np.where(a, w["sharp"][0] * z + w["sharp"][1] * s, np.where(b, w["soft"][0] * z + w["soft"][1] * t, np.nan)))


# The weights are learned from archived prices, taken somewhere between opening and close: they hold about two hours before the
# start. Earlier the market knows less. 1 011 matches with opening and closing prices show two things: the closing price is
# 0.35 model + 0.66 opening, and the results follow both the model and the closing price. Together that gives EARLY, the weights of
# the model and of the market as a whole. Just before the start LATE of the model's weight goes to the market.
EARLY, LATE = (0.75, 0.33), 0.20
EARLY_HOURS, MIDDLE_HOURS, LATE_HOURS = 12.0, 2.2, 1.0


def at_hour(w: dict[str, Any], hours: float | None, tour: str = "ITF") -> dict[str, Any]:
    """Weights for a match of this tour that starts in so many hours."""
    h = EARLY_HOURS if hours is None else min(EARLY_HOURS, max(LATE_HOURS, hours))
    if tour != "ITF":
        w, h = w | TOURS.get(tour, {}), min(h, MIDDLE_HOURS)
    out = dict(w)
    for case in ("both", "sharp", "soft"):
        model, books = w[case][0], w[case][1:]
        total = sum(books)
        if h >= MIDDLE_HOURS:
            t = math.log(h / MIDDLE_HOURS) / math.log(EARLY_HOURS / MIDDLE_HOURS)
            to_model, to_market = t * max(0.0, EARLY[0] - model), t * min(0.0, EARLY[1] - total)
        else:
            to_market = math.log(MIDDLE_HOURS / h) / math.log(MIDDLE_HOURS / LATE_HOURS) * LATE * model
            to_model = -to_market
        out[case] = [model + to_model, *(b * (1 + to_market / total) for b in books)]
    return out


def good(ev: Any, odds: Any, chance: Any, tax: float = 0.0) -> Any:
    """Is a price good enough for a pick? ev: the value after this tax; chance: the fair one."""
    return (chance >= MIN_CHANCE) & (ev >= (MIN_EV_TAX if tax else MIN_EV)) & (odds >= MIN_ODDS) & (odds <= MAX_ODDS)


def stake(chance: float, odds: float, tax: float = 0.0) -> float:
    """Units: an eighth of Kelly."""
    o = odds * (1 - tax)
    if o <= 1:
        return 0.0
    full = (chance * o - 1) / (o - 1)
    return round(min(STAKE[1], max(STAKE[0], KELLY * full / UNIT)), 1)


# ---------------------------------------------------------------- the live page
def read_market(odds: list[dict[str, Any]], w: dict[str, Any]) -> tuple[float | None, float | None]:
    """Log-odds of player 1 at Pinnacle and at the average of the others, margin taken out."""
    sharp = [math.log(q["k2"] / q["k1"]) for q in odds if q["book"] == "pinnacle"]
    soft = [math.log(q["k2"] / q["k1"]) for q in odds if q["book"] != "pinnacle"]
    return (w["pin_slope"] * sharp[0] if sharp else None), (w["mar_slope"] * sum(soft) / len(soft) if soft else None)


def judge(match: dict[str, Any], w: dict[str, Any], hours: float | None, playable: set[str], tour: str = "ITF") -> dict[str, Any] | None:
    """Adds market and fair chance of player 1 and the best prices to a match; returns the pick, if there is one."""
    odds = match["odds"]
    sharp, soft = read_market(odds, w)
    match["market"] = match["fair"] = match["sharp1"] = match["sharp2"] = match["best1"] = match["best2"] = None
    if sharp is None and soft is None:
        return None
    now = at_hour(w, hours, tour)
    nan = float("nan")
    fair = float(mix(logit(match["model"]), nan if sharp is None else sharp, nan if soft is None else soft, now))
    # what bookmakers think, without the model
    share = now["both"][1] / (now["both"][1] + now["both"][2])
    match["market"] = clean(expit(sharp if soft is None else soft if sharp is None else share * sharp + (1 - share) * soft))
    match["fair"] = clean(expit(fair))
    match["wait"] = tour != "ITF" and sharp is None
    pin = next((q for q in odds if q["book"] == "pinnacle"), None)
    if pin:
        match["sharp1"], match["sharp2"] = pin["k1"], pin["k2"]
    picks = []
    for side in (1, 2):
        offers = [q for q in odds if q["book"] in playable]
        if not offers:
            continue
        top = max(offers, key=lambda q: q[f"k{side}"])
        k, p, q = top[f"k{side}"], expit(fair if side == 1 else -fair), match["model"] if side == 1 else 1 - match["model"]
        match[f"best{side}"] = k
        ev = p * k - 1
        if good(ev, k, p) and not match["wait"]:
            after = p * k * (1 - TAX) - 1
            picks.append(dict(mid=match["mid"], side=side, book=top["book"], odds=k, fair=clean(p), model=clean(q), market=clean(match["market"] if side == 1 else 1 - match["market"]), ev=clean(ev), ev_tax=clean(after),
                              taxed=bool(after >= MIN_EV_TAX), units=stake(p, k), units_tax=stake(p, k, TAX) if after >= MIN_EV_TAX else 0.0, limit=clean((1 + MIN_EV) / p, 2), limit_tax=clean((1 + MIN_EV_TAX) / p / (1 - TAX), 2)))
    return max(picks, key=lambda x: x["ev"]) if picks else None


def share_out(picks: list[dict[str, Any]], day: Any) -> None:
    """Fit the stakes of every day into DAY units; `day` gives the day of a pick. With and without tax on their own."""
    for key in ("units", "units_tax"):
        total: dict[str, float] = {}
        for x in picks:
            total[day(x)] = total.get(day(x), 0.0) + x[key]
        for x in picks:
            if x[key]:
                x[key] = max(0.1, round(x[key] * min(1.0, DAY / total[day(x)]), 1))


__all__ = ["at_hour", "judge", "read_market", "share_out", "TAX", "MIN_EV", "MIN_EV_TAX", "MIN_ODDS", "MAX_ODDS", "MIN_CHANCE", "MIN_MATCHES", "TOURS", "KELLY", "UNIT", "STAKE", "DAY", "mix_weights", "mix", "good", "stake", "clean", "expit", "logit"]
