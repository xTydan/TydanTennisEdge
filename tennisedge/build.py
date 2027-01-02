"""One refresh: read results, draws and prices, forecast the coming matches, grade the finished ones, write the page data.

    python -m tennisedge.build --out site
"""
from __future__ import annotations

import argparse
import logging
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import MODEL_VERSION, archive, discord, fixtures, forecast as fc, journal, market, odds, players as pl, ratings, score
from .common import DATA, LOG, MODELS, NOW, ROOT, WARSAW, clean, day_number, expit, iso, parse_time, pretty, read_json, utcnow, warsaw_date, write_json
from .form import usual_serve

WEB = ROOT / "web"
KEPT = NOW / "record"               # the record between two commits, see journal.take_newer
DETAILS = NOW / "details"           # forecasts of the matches on the page
AHEAD = timedelta(hours=60)         # how far ahead prices are read
FEWER = 0.99                        # the archive must not be smaller than the one the model has learned from
WAITING = ("TP", "PA", "IP", "")    # match status in the draws: to be played, being played
ROUND = {"Qualifying round 1": "qualifying, round 1", "Qualifying round 2": "qualifying, round 2", "Qualifying final": "qualifying, final round", "Round of 128": "round of 128", "Round of 64": "round of 64",
         "Round of 32": "round of 32", "Round of 16": "round of 16", "Quarterfinals": "quarter-final", "Semifinals": "semi-final", "Final": "final"}
# the record kept the names in Polish until 2 January 2027; finished matches stay on the page for two days
ROUND_BEFORE = dict(zip(("kwalifikacje, 1. runda", "kwalifikacje, 2. runda", "finał kwalifikacji", "1/64 finału", "1/32 finału", "1/16 finału", "1/8 finału", "ćwierćfinał", "półfinał", "finał"), ROUND.values()))


class Sources:
    """What answered and what did not; shown on the page."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def add(self, name: str, ok: bool, note: str) -> None:
        self.rows.append(dict(name=name, ok=ok, note=note))
        (LOG.info if ok else LOG.warning)("%s: %s", name, note)


# ---------------------------------------------------------------- matches to forecast
def split(m: pd.DataFrame, now: datetime) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Finished matches and those of the present events that wait for a result."""
    today = day_number(now)
    done = m[m.done == 1]
    wait = (m.done == 0) & m.status.fillna("").isin(WAITING) & (m.start_day >= today - 8) & (m.start_day <= today + 8)
    return done, m[wait].drop_duplicates("mid")


def table_for(done: pd.DataFrame, coming: pd.DataFrame, asks: pd.DataFrame, starts: dict[int, datetime], now: datetime) -> pd.DataFrame:
    """History, coming matches with their real day, and the questions about present ratings, in the order of time."""
    today = day_number(now)
    c = coming.copy()
    c["day"] = [max(today, day_number(starts[i]) if i in starts else int(d)) for i, d in zip(c.mid, c.day)]
    c["done"] = 0
    parts = [done, c, asks.astype({k: done[k].dtype for k in ("p1", "p2", "women", "surf", "mid") if k in asks})]
    return pd.concat(parts, ignore_index=True).sort_values(["day", "start_day", "ro", "mid"], kind="stable").reset_index(drop=True)


REASONS = {"Strength (all results)": ("n60", "n120", "n250", "n500", "n1100", "elo", "elos"), "Odds from earlier matches": ("m120", "m400"), "Form": ("fast", "slow", "mfast", "mslow", "last_res", "last_share", "ev_res", "streak", "lossdays"),
           "Experience and level": ("n", "n365", "ns", "lv", "n120i", "n250i", "n1100i", "m120i", "m400i", "career", "tour365", "nat_n", "surf60"), "Rhythm and fatigue": ("n30", "n90", "rest", "g2", "g7", "hurt", "n14", "lastday_g", "ev_m", "ev_g", "wo_last", "travel", "newsurf")}


def reasons(model: Any, s: pd.DataFrame, m: pd.DataFrame) -> list[dict[str, float]]:
    """How much each group of signals moves the forecast towards player 1, in log-odds."""
    a, b = fc.view(s, m), fc.view(s, m, turned=True)
    one, two = np.asarray(model.predict(a, pred_contrib=True)), np.asarray(model.predict(b, pred_contrib=True))
    x = pd.DataFrame((one - two)[:, :-1] / 2, columns=a.columns)
    out = []
    groups = {name: [c for c in x.columns if c.removeprefix("d_").rstrip("12") in keys or c.removeprefix("d_") in keys] for name, keys in REASONS.items()}
    rest = [c for c in x.columns if not any(c in g for g in groups.values())]
    for i in range(len(x)):
        row = {name: clean(x[cols].iloc[i].sum(), 3) for name, cols in groups.items()}
        out.append(row | {"Match conditions": clean(x[rest].iloc[i].sum(), 3)})
    return out


# ---------------------------------------------------------------- the refresh
def build(now: datetime, out: Path, models_dir: Path = MODELS, data: Path = DATA, details: Path = DETAILS, workers: int = 2) -> dict[str, Any]:
    """Returns what is written to data/index.json. data: the record (journal); details: forecasts of the matches shown now."""
    src = Sources()
    models = fc.Models(models_dir)
    p = models.params
    m, people = archive.load(now)
    done, coming = split(m, now)
    if len(done) < FEWER * p["matches"]:
        raise archive.ArchiveError(f"only {len(done)} finished matches instead of at least {p['matches']}: a file is missing")
    names, nations = dict(zip(people.pid, people.name.map(pretty))), dict(zip(people.pid, people.nat))
    women = {**dict(zip(m.p1, m.women)), **dict(zip(m.p2, m.women))}
    fresh = archive.newest(now)
    age = (now - fresh) if fresh else None
    src.add("Results and draws", bool(age is not None and age < timedelta(hours=6)), f"as of {fresh.astimezone(WARSAW).day} {fresh.astimezone(WARSAW):%b, %H:%M} Warsaw time, {len(done):,} matches since 2017" if fresh else "nobody knows from when")
    # prices
    quotes, errors = odds.read_all(now, AHEAD)
    linked, left = fixtures.link(quotes, coming, names)
    fixtures.report_left(left)
    starts = {mid: t for mid, v in linked.items() if (t := fixtures.start_time(v, now))}
    # ratings and forecasts
    today = day_number(now)
    recent = done[done.day > today - 365]
    active = sorted({(int(i), int(women[i])) for i in {*recent.p1, *recent.p2, *coming.p1, *coming.p2}})
    asks = pl.questions(active + [(i, w) for w in (0, 1) for i in [next(a for a, v in active if v == w)] if sum(v == w for _, v in active) % 2], today, done.columns)
    full = table_for(done, coming, asks, starts, now)
    prior = ratings.priors(done, nations, p["prior"])
    s = fc.signals(full, prior, today, workers, nations)
    ask, wait = (full.mid < 0).to_numpy(), full.mid.isin(set(coming.mid)).to_numpy()
    strength = pl.present(full[ask], s[ask])
    c, cs = full[wait].reset_index(drop=True), s[wait].reset_index(drop=True)
    z = fc.both_views(models.win, cs, c) if len(c) else np.array([])
    why = reasons(models.win, cs, c) if len(c) else []
    for key in fixtures.turned_books(linked, {int(i): float(v) for i, v in zip(c.mid, z)} if len(c) else {}):
        errors[key] = "favourites the other way round than in the model, odds left out"
        linked = {mid: [o for o in v if o["book"] != key] for mid, v in linked.items()}
    for key, book in odds.BOOKS.items():
        n = sum(any(o["book"] == key for o in v) for v in linked.values())
        src.add(book.name, key not in errors, errors.get(key) or (f"odds for {n} match{'es' if n != 1 else ''}" if n else "no matches of ours right now"))
    serve = usual_serve(c) + cs.serve_1.to_numpy(float) + cs.serve_2.to_numpy(float) if len(c) else []
    careers = pl.Careers(done, {*c.p1, *c.p2}, names, nations, today)
    playable = {k for k, b in odds.BOOKS.items() if b.polish}
    j = journal.load(data / "journal.json")
    details.mkdir(parents=True, exist_ok=True)
    shown, picks = [], []
    for i, r in enumerate(c.itertuples()):
        offers = [{k: o[k] for k in ("book", "k1", "k2")} for o in linked.get(r.mid, [])]
        old = j["matches"].get(str(r.mid)) or {}
        at = starts.get(r.mid) or parse_time(old.get("starts"))                 # prices disappear at the start, the time is remembered
        base = dict(mid=int(r.mid), starts=iso(at), day=pl.day_date(r.day), event=str(r.event), women=int(r.women), level=int(r.level), surf=int(r.surf), nation=str(r.nation or ""), q=int(r.q), round=ROUND.get(r.round_name, ""),
                    p1=int(r.p1), p2=int(r.p2), name1=names.get(r.p1, "?"), name2=names.get(r.p2, "?"), nat1=nations.get(r.p1) or "", nat2=nations.get(r.p2) or "", seed1=_seed(r.seed1), seed2=_seed(r.seed2),
                    model=clean(expit(z[i])), state="pre", odds=offers, r1=round(strength[r.p1]["clay" if r.surf == 2 else "hard"]), r2=round(strength[r.p2]["clay" if r.surf == 2 else "hard"]))
        known = [int(cs.n_1[i]), int(cs.n_2[i])]
        base["new"] = [n < market.MIN_MATCHES for n in known]
        # after the start only the record counts; a price that is still offered as pre-match means that the match has not begun
        if at and at <= now - timedelta(minutes=0 if not offers else 15) or r.status in ("PA", "IP"):
            base |= dict(state="in", odds=[]) | {k: old[k] for k in ("model", "market", "fair", "best1", "best2") if old.get(k) is not None}
        hours = (at - now).total_seconds() / 3600 if at else None
        pick = market.judge(base, p["market"], hours, playable, str(r.tour)) if base["state"] == "pre" else None
        if pick and min(known) < market.MIN_MATCHES:
            pick = None
        if base["state"] == "pre":
            journal.record(j, base, pick, now)
            tables = score.match_tables(expit(z[i]), float(serve[i]), score.SPREAD[r.women], score.short_format(r.q, r.women, r.level))
            who = [careers.about(int(x), int(r.surf)) | dict(rating={k: round(v) for k, v in strength[x].items()}) for x in (r.p1, r.p2)]
            write_json(details / f"{r.mid}.json", base | dict(at=iso(now), players=who, meetings=careers.meetings(int(r.p1), int(r.p2)), reasons=why[i], short=score.short_format(r.q, r.women, r.level),
                                                             sets=[clean(x) for x in tables["sets"]], first=clean(tables["first"]), total=ladder(tables["total"], 12, 36), margin=ladder(tables["margin"], score.MOST - 13, score.MOST + 13, score.MOST)))
        if pick:
            picks.append(pick | {k: base[k] for k in ("event", "women", "surf", "starts", "name1", "name2", "p1", "p2", "nat1", "nat2", "round")} | dict(offers=offers))
        shown.append(base | dict(pick=pick["side"] if pick else 0))
    market.share_out(picks, lambda x: warsaw_date(x["starts"]))
    for x in sorted(picks, key=lambda x: -x["ev"])[:15]:
        LOG.info("pick: %s, %s - %s: %s at %s %s, value %+.0f%% (fair %.0f%%, model %.0f%%, market %.0f%%)", x["event"], x["name1"], x["name2"], x[f"name{x['side']}"], x["book"], x["odds"], *(100 * x[k] for k in ("ev", "fair", "model", "market")))
    fresh_units = {str(q["mid"]): q for q in picks}             # a new pick is stored with the stake that is shown
    for x in j["picks"]:
        q = fresh_units.get(str(x["mid"]))
        if q and x["at"] == iso(now):
            x["units"], x["units_tax"] = q["units"], q["units_tax"]
        elif q and x.get("at_tax") == iso(now):
            x["units_tax"] = q["units_tax"]
    # results
    since = done[done.day >= today - 12]
    results = {int(r.mid): dict(p1=int(r.p1), y=int(r.y), wo=int(r.wo), ret=int(r.ret), score=str(r.score or "")) for r in since.itertuples()}
    graded = journal.grade(j, results, now, data / "matches")
    LOG.info("%s matches forecast, %s with prices, %s picks, %s graded", len(shown), sum(map(bool, linked.values())), len(picks), graded)
    shown += finished(j, {x["mid"] for x in shown}, now)
    shown.sort(key=lambda x: (x["starts"] or x["day"] + "T23:59", x["event"], x["mid"]))
    shutil.rmtree(out / "data", ignore_errors=True)
    (out / "data").mkdir(parents=True, exist_ok=True)
    for x in shown:
        path = details / f"{x['mid']}.json"
        x["detail"] = path.exists()
        if path.exists():
            shutil.copy2(path, out / "data" / f"match-{x['mid']}.json")
    for path in details.glob("*.json"):                         # old details are not needed any more
        if int(path.stem) not in {x["mid"] for x in shown}:
            path.unlink()
    journal.save(j, data / "journal.json", now)
    write_json(out / "data" / "players.json", dict(generated_at=iso(now), players=pl.table(strength, done, women, names, nations, today)))
    payload = dict(
        version=MODEL_VERSION, generated_at=iso(now), trained_at=p["trained_at"], matches_known=int(len(done)), itf_known=int((done.tour == "ITF").sum()), players_known=p["players"], sources=src.rows,
        books={k: dict(name=b.name, polish=b.polish, url=b.url) for k, b in odds.BOOKS.items()}, scale=pl.POINTS,
        rules=dict(tax=market.TAX, min_ev=market.MIN_EV, min_ev_tax=market.MIN_EV_TAX, min_odds=market.MIN_ODDS, max_odds=market.MAX_ODDS, min_chance=market.MIN_CHANCE, kelly=market.KELLY, stake=list(market.STAKE), day=market.DAY, matches=market.MIN_MATCHES),
        matches=shown, picks=sorted(picks, key=lambda x: -x["ev"]), history=sorted(j["picks"], key=lambda x: (x["starts"] or "", x["at"]), reverse=True)[:600],
        record=journal.summary(data / "matches"), report=read_json(models_dir / "report.json") or {})
    write_json(out / "data" / "index.json", payload)
    return payload


def _seed(value: Any) -> int | None:
    x = pd.to_numeric(value, errors="coerce")
    return int(x) if x == x and x else None


def ladder(chances: np.ndarray, first: int, last: int, zero: int = 0) -> list[Any]:
    """[first line, [chance of more than it, than the next one ...]] in thousandths; `zero` is the place of 0 in the table."""
    more = 1 - np.cumsum(chances)
    return [first - zero, [int(round(1000 * max(0.0, min(1.0, x)))) for x in more[first:last + 1]]]


def finished(j: dict[str, Any], have: set[int], now: datetime) -> list[dict[str, Any]]:
    """Matches of the last two days from the record: the forecast made before the start and the result."""
    out = []
    for mid, e in j["matches"].items():
        if int(mid) in have or e["status"] == "pending" or now - parse_time(e.get("starts") or e["at"]) > timedelta(hours=48):
            continue
        keep = ("event", "women", "level", "surf", "q", "round", "p1", "p2", "name1", "name2", "starts", "model", "market", "fair", "best1", "best2", "score")
        out.append({k: e.get(k) for k in keep} | dict(round=ROUND_BEFORE.get(e.get("round"), e.get("round")), mid=int(mid), day=warsaw_date(e.get("starts") or e["at"]), state="void" if e["status"] == "void" else "post", result=e.get("result"), ret=e.get("ret", 0), odds=[], pick=0))
    return out


def main() -> int:
    p = argparse.ArgumentParser(description="Refresh the Tennis EDGE page.")
    p.add_argument("--out", type=Path, default=ROOT / "site")
    p.add_argument("--data", type=Path, default=DATA, help="folder of the record")
    p.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    now = utcnow()
    args.out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(WEB, args.out, dirs_exist_ok=True)
    due = journal.take_newer(KEPT, args.data, now)
    build(now, args.out, data=args.data, workers=args.workers)
    (args.out / discord.FILE).write_bytes(discord.workbook(journal.load(args.data / "journal.json")["picks"], now))
    journal.copy(args.data, KEPT)
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"commit={'true' if due else 'false'}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
