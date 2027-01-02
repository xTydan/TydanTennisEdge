"""The record: every forecast is stored before the match, frozen at the start and graded afterwards.

data/journal.json       matches of the last days (last forecast and prices before the start) and all picks as they first appeared
data/matches/*.csv      one line per graded match, to check the model and later re-fit the mixture with the market

A pick counts from the moment it first appears, at the price of that moment, whatever happens later. That is what somebody
following the list would have got. The list after tax is stricter, so a pick may appear there later, when its price has gone up;
it then has a price of its own (odds_tax, book_tax, at_tax). `closing` compares the price with the last market before the start:
above zero, the pick was bought cheaper than the market thought in the end.
"""
from __future__ import annotations

import csv
import math
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .common import clean, expit, iso, parse_time, read_json, warsaw_date, write_json
from .market import TAX

COLUMNS = ["date", "mid", "event", "women", "level", "surf", "q", "p1", "p2", "model", "market", "fair", "sharp1", "sharp2", "best1", "best2", "seen", "starts", "result", "score"]
KEEP = timedelta(days=5)                     # graded matches stay in the journal for so long
VOID_AFTER = timedelta(days=9)               # an ITF match without a result after a week was not played
COMMIT_EVERY = timedelta(hours=11, minutes=30)


def load(path: Path) -> dict[str, Any]:
    j = read_json(path, {}) or {}
    return dict(version=1, at=j.get("at"), matches=j.get("matches") or {}, picks=j.get("picks") or [])


def save(j: dict[str, Any], path: Path, now: datetime) -> None:
    j["at"] = iso(now)
    write_json(path, j)


def copy(source: Path, target: Path) -> None:
    """The journal and its lines belong together, so they are always copied as one."""
    shutil.rmtree(target / "matches", ignore_errors=True)
    if (source / "matches").exists():
        shutil.copytree(source / "matches", target / "matches")
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "journal.json", target / "journal.json")


def take_newer(kept: Path, data: Path, now: datetime) -> bool:
    """The record goes into the repository twice a day and is kept in the cache in between. Bring the newer copy into `data`
    and tell whether it is time to commit again."""
    committed, cached = (load(p / "journal.json")["at"] for p in (data, kept))
    if cached and (not committed or cached > committed):
        copy(kept, data)
    return not committed or now - parse_time(committed) >= COMMIT_EVERY


# ---------------------------------------------------------------- before the start
def record(j: dict[str, Any], match: dict[str, Any], pick: dict[str, Any] | None, now: datetime) -> None:
    """Store the present forecast of a match that has not started, the prices, and a pick seen for the first time."""
    mid = str(match["mid"])
    old = j["matches"].get(mid) or {}
    keep = ("event", "women", "level", "surf", "q", "round", "p1", "p2", "name1", "name2", "starts", "model", "market", "fair", "sharp1", "sharp2", "best1", "best2")
    e = old | {k: match.get(k) for k in keep if match.get(k) is not None or k not in old}
    e |= dict(status="pending", at=iso(now), seen=old.get("seen") or iso(now))
    j["matches"][mid] = e
    mine = next((x for x in j["picks"] if str(x["mid"]) == mid), None)
    if mine:
        mine["starts"] = match.get("starts") or mine["starts"]
        mine["live"] = bool(pick and pick["side"] == mine["side"])              # still a value pick at the present price
        same = next((q for q in match.get("odds") or [] if q["book"] == mine["book"]), None)
        if same:
            mine["last"] = same["k1"] if mine["side"] == 1 else same["k2"]
        if match.get("market") is not None:
            mine["end"] = clean(match["market"] if mine["side"] == 1 else 1 - match["market"])
            mine["end_at"] = iso(now)
        if pick and pick["taxed"] and not mine["taxed"] and pick["side"] == mine["side"]:
            mine |= dict(taxed=True, odds_tax=pick["odds"], book_tax=pick["book"], ev_tax=pick["ev_tax"], units_tax=pick["units_tax"], at_tax=iso(now))
    elif pick:
        j["picks"].append({k: pick.get(k) for k in ("mid", "side", "book", "odds", "fair", "model", "market", "ev", "ev_tax", "units", "units_tax", "taxed")} | dict(
            event=match["event"], women=match["women"], surf=match["surf"], name1=match["name1"], name2=match["name2"], starts=match["starts"], at=iso(now), status="pending", live=True, last=pick["odds"],
            end=pick.get("market"), end_at=iso(now)))


# ---------------------------------------------------------------- after the match
REFUND = dict(status="void", profit=0.0, profit_tax=0.0)


def grade(j: dict[str, Any], results: dict[int, dict[str, Any]], now: datetime, folder: Path) -> int:
    """results: finished matches by number: p1, y (1 when p1 won), wo, ret, score. Returns how many were graded."""
    rows, n = [], 0
    for mid, e in j["matches"].items():
        if e["status"] != "pending":
            continue
        r = results.get(int(mid))
        if r is None:
            if now - parse_time(e.get("starts") or e["at"]) > VOID_AFTER:
                e.update(status="void", graded=iso(now))
            continue
        won = r["y"] if r["p1"] == e["p1"] else 1 - r["y"]                       # the source may list the players the other way round now
        e.update(status="void" if r["wo"] else "done", result=int(won), score=r["score"], ret=int(r["ret"]), graded=iso(now))
        n += 1
        if not r["wo"]:
            day = (parse_time(e.get("starts") or e["at"])).strftime("%Y-%m-%d")
            rows.append([day, mid, *(e.get(k) for k in COLUMNS[2:-2]), int(won), r["score"]])
    _append(folder, rows)
    for x in j["picks"]:
        if x["status"] in ("won", "lost") and x.get("ret"):
            x.update(REFUND)                                                      # graded before retirements were refunded
        if x["status"] != "pending":
            continue
        e = j["matches"].get(str(x["mid"])) or {}
        if e.get("status") == "void":
            x.update(status="void", profit=0.0, profit_tax=0.0, score=e.get("score"))
        elif e.get("status") == "done" and e.get("ret"):
            x.update(REFUND, score=e["score"], ret=1)                             # not played to the end: the stake comes back, whoever went through
        elif e.get("status") == "done":
            won = e["result"] == (1 if x["side"] == 1 else 0)
            taxed = x.get("odds_tax") or x["odds"]
            against = lambda odds, since: clean(odds * x["end"] - 1) if x.get("end") and x.get("end_at", "") > since else None  # noqa: B023, E731
            x.update(status="won" if won else "lost", score=e["score"], ret=0, profit=clean(x["odds"] - 1 if won else -1.0, 3), profit_tax=clean(taxed * (1 - TAX) - 1 if won else -1.0, 3),
                     closing=against(x["odds"], x["at"]), closing_tax=against(taxed, x.get("at_tax") or x["at"]))
        else:
            continue
        x.pop("live", None)
    for mid in [k for k, e in j["matches"].items() if e["status"] != "pending" and now - parse_time(e["graded"]) > KEEP]:
        del j["matches"][mid]
    return n


def _append(folder: Path, rows: list[list[Any]]) -> None:
    for month in sorted({r[0][:7] for r in rows}):
        path = folder / f"{month}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            if new:
                w.writerow(COLUMNS)
            w.writerows(r for r in rows if r[0][:7] == month)


# ---------------------------------------------------------------- summary
def _loss(p: float, y: int) -> float:
    p = min(0.999, max(0.001, p))
    return -math.log(p if y else 1 - p)


def summary(folder: Path) -> dict[str, Any]:
    """How the stored forecasts did: all matches, and those that also had a price."""
    n, right, loss, both, sums = 0, 0, 0.0, 0, [0.0, 0.0, 0.0]
    # the same for every day: matches, named winners, error; then matches with a price and the errors of the model, the market and both
    days: dict[str, list[float]] = {}
    for path in sorted(folder.glob("*.csv")):
        with path.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                p, y = float(r["model"]), int(r["result"])
                n, right, loss = n + 1, right + ((p >= 0.5) == (y == 1)), loss + _loss(p, y)
                d = days.setdefault(warsaw_date(r["starts"]) if r["starts"] else r["date"], [0, 0, 0.0, 0, 0.0, 0.0, 0.0])
                d[0], d[1], d[2] = d[0] + 1, d[1] + ((p >= 0.5) == (y == 1)), d[2] + _loss(p, y)
                if r["market"] and r["fair"]:
                    both += 1
                    d[3] += 1
                    for i, c in enumerate(("model", "market", "fair")):
                        sums[i] += _loss(float(r[c]), y)
                        d[4 + i] += _loss(float(r[c]), y)
    out: dict[str, Any] = dict(matches=n)
    if n:
        out |= dict(accuracy=clean(right / n), log_loss=clean(loss / n), days={k: [clean(x, 3) if isinstance(x, float) else int(x) for x in v] for k, v in sorted(days.items())})
    if both:
        out["priced"] = dict(matches=both, model=clean(sums[0] / both), market=clean(sums[1] / both), fair=clean(sums[2] / both))
    return out


__all__ = ["copy", "expit", "grade", "load", "record", "save", "summary", "take_newer"]
