"""All matches since 2017 with statistics, earlier prices and the draws of the coming days.

The data comes from the public project github.com/scottypbets2-del/tennis. It reads the ITF's draws about every 30 minutes and
keeps them as SQLite files: finished seasons in the repository, the current one in its release. Tour matches, serve statistics
and past prices (Pinnacle, Marathonbet) lie next to them. Raw files are only cached, never published here.

    itf-<year>.db, tennis.db       ITF draws of a finished season, of the current one
    api-<year>.db                  ATP, WTA and Challenger matches with statistics
    itfodds-<year>.db, odds-<year>.db   prices (and ITF statistics)
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

from .common import FIRST_SEASON, LOG, NOW, PAST, USER_AGENT, day_number, name_key, read_json, utcnow, write_json

PROJECT = "scottypbets2-del/tennis"
FINISHED = f"https://raw.githubusercontent.com/{PROJECT}/main/data/history/"
CURRENT = f"https://github.com/{PROJECT}/releases/download/data/"
MERGES = f"https://raw.githubusercontent.com/{PROJECT}/main/data/"
STATS = ["spp", "fsw", "ssw"]                    # serve points played, won on the first and on the second serve
BOOKS = {"Pinnacle": "pin", "Marathonbet": "mar"}
VERSION = 4                                      # raise when the columns of the season tables change

HARD, INDOOR, CLAY, GRASS, CARPET = range(5)
ROUNDS = {"Qualifying round 1": 0, "Qualifying round 2": 1, "Qualifying final": 2, "Round of 128": 3, "Round of 64": 4, "Round of 36": 4,
          "Round of 32": 5, "Round of 24": 5, "Round of 16": 6, "Quarterfinals": 7, "Semifinals": 8, "Final": 9}
# usual day of a round, counted from the Monday of the event; used where the real date is not known
USUAL_DAY = {"Round of 128": 0, "Round of 64": 1, "Round of 36": 0, "Round of 32": 1, "Round of 24": 1, "Round of 16": 3, "Quarterfinals": 4, "Semifinals": 5, "Final": 6}
LEVELS = {"CH": 90, "CH50": 80, "CH75": 90, "CH80": 90, "CH90": 90, "CH100": 100, "CH110": 105, "CH125": 110, "CH175": 125, "WTA125": 125, "ATP250": 250, "WTA250": 250,
          "ATP500": 500, "WTA500": 500, "M1000": 1000, "WTA1000": 1000, "GS": 2000, "Finals": 1500, "Futures": 15}


class ArchiveError(RuntimeError):
    pass


# ---------------------------------------------------------------- files
class Files:
    """Downloads with a memory: a file is fetched again only when the server says it has changed."""

    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT

    def get(self, name: str, places: list[str], folder: Path, max_age: timedelta | None = None, must: bool = False) -> Path | None:
        """Path of the newest copy, None when the file does not exist (an error if it must). An unreachable server is an error
        only without a copy. A file of a release is gone for some seconds while a new version is uploaded, so a file that was
        there before does not count as deleted, and one that must exist is asked for again."""
        path, stamp = folder / name, folder / (name + ".json")
        known = read_json(stamp, {}) if path.exists() else {}
        if known and max_age and time.time() - known.get("checked", 0) < max_age.total_seconds():
            return path
        error: Any = None
        for wait in (0, 3, 10, 30, 60) if must and not known else (0, 3, 10):
            time.sleep(wait)
            missing = 0
            for place in sorted(places, key=lambda x: x != known.get("place")):
                try:
                    if self._fetch(place + name, path, stamp, place, known if known.get("place") == place else {}):
                        return path
                    missing += 1
                except requests.RequestException as exc:
                    error = exc
            if missing == len(places):
                error = "missing"
                if not must or known:
                    break
        if known:
            LOG.warning("%s: %s, using the copy from %s", name, error, known.get("modified"))
            return path
        if must or error != "missing":
            raise ArchiveError(f"{name}: {error}")
        return None

    def _fetch(self, url: str, path: Path, stamp: Path, place: str, known: dict[str, Any]) -> bool:
        """Bring the file if it has changed; False when it is not there."""
        head = {k: known[v] for k, v in (("If-None-Match", "etag"), ("If-Modified-Since", "modified")) if known.get(v)}
        with self.session.get(url, headers=head, timeout=120, stream=True) as r:
            if r.status_code == 404:
                return False
            if r.status_code == 304:
                write_json(stamp, known | dict(checked=time.time()))
                return True
            r.raise_for_status()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            with tmp.open("wb") as fh:
                for chunk in r.iter_content(1 << 20):
                    fh.write(chunk)
            if path.suffix == ".db":
                with tmp.open("rb") as fh:
                    if fh.read(15) != b"SQLite format 3":
                        raise requests.RequestException("not a database")
            tmp.replace(path)
            write_json(stamp, dict(place=place, etag=r.headers.get("ETag"), modified=r.headers.get("Last-Modified"), checked=time.time()))
            return True


def tables(con: sqlite3.Connection) -> set[str]:
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def connect(path: Path) -> closing:
    return closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True))


# ---------------------------------------------------------------- scores
SET = re.compile(r"(\[?)(\d+)-(\d+)(?:\(\d+\))?\]?")


def read_score(score: Any) -> tuple[int, int, int, int, int, int]:
    """Games and sets of the winner and the loser, tie-breaks, and whether a match tie-break decided: '6-4 3-6 [10-7]' -> 9, 10, 2, 1, 0, 1."""
    wg = lg = ws = ls = ties = short = n = 0
    for bracket, a_, b_ in SET.findall(score if isinstance(score, str) else ""):
        a, b = int(a_), int(b_)
        n += 1
        if bracket or (n >= 3 and max(a, b) >= 10 and min(a, b) <= max(a, b) - 2 and max(a, b) != 6):
            short, ws, ls = 1, ws + (a > b), ls + (b > a)
            continue
        wg, lg = wg + a, lg + b
        if max(a, b) >= 6 and (abs(a - b) >= 2 or max(a, b) == 7):
            ws, ls = ws + (a > b), ls + (b > a)
        ties += (a, b) in ((7, 6), (6, 7))
    return wg, lg, ws, ls, ties, short


def level_of(category: Any) -> int:
    """Prize level as a number: M15 -> 15, W75 -> 75, Challengers and the tours by their weight."""
    text = str(category or "")
    return LEVELS.get(text) or int(re.sub(r"\D", "", text) or 15)


# ---------------------------------------------------------------- one season
MATCHES = """SELECT m.match_id mid, m.tournament_key key, m.draw, m.round, m.round_name, m.status, m.result_note note, m.p1_id p1, m.p2_id p2, m.winner_id winner,
             m.p1_seed seed1, m.p2_seed seed2, m.p1_entry entry1, m.p2_entry entry2, m.score, t.name event, t.tour, t.category cat, t.nation, t.city, t.surface,
             t.indoor_outdoor roof, t.start_date start FROM matches m JOIN tournaments t USING (tournament_key) WHERE m.p1_id IS NOT NULL AND m.p2_id IS NOT NULL"""


def read_draws(path: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Matches with two known players, the players, statistics per match and player."""
    with connect(path) as con:
        have = tables(con)
        m = pd.read_sql(MATCHES, con)
        m["date"] = None
        if "match_links" in have:
            dates = pd.read_sql("SELECT match_id mid, match_date FROM match_links WHERE match_date IS NOT NULL", con)
            m["date"] = m.mid.map(dict(zip(dates.mid, dates.match_date)))
        players = pd.read_sql("SELECT player_id pid, name, nationality nat FROM players", con)
        stats = read_stats(con, have)
    m = m[m.p1 != m.p2]
    return m.reset_index(drop=True), players, stats


def read_stats(con: sqlite3.Connection, have: set[str]) -> pd.DataFrame:
    parts = []
    if "stats_wide" in have:
        parts.append(pd.read_sql(f"SELECT match_id mid, player_id pid, {', '.join(STATS)} FROM stats_wide", con))
    if "match_stats" in have:                    # the live file keeps one row per statistic
        names = {"Serve Points Played": "spp", "First Serve Points Won": "fsw", "Second Serve Points Won": "ssw"}
        s = pd.read_sql(f"SELECT match_id mid, player_id pid, stat, value FROM match_stats WHERE set_number = 0 AND stat IN ({','.join('?' * len(names))})", con, params=list(names))
        if len(s):
            parts.append(s.assign(stat=s.stat.map(names)).pivot_table(index=["mid", "pid"], columns="stat", values="value", aggfunc="last").reindex(columns=STATS).reset_index())
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["mid", "pid", *STATS])


def read_prices(path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    with connect(path) as con:
        have = tables(con)
        if "ms_odds" not in have:
            return pd.DataFrame(), pd.DataFrame(columns=["mid", "pid", *STATS])
        cols = {r[1] for r in con.execute("PRAGMA table_info(ms_odds)")}
        first = "p1_id" if "p1_id" in cols else "NULL"
        o = pd.read_sql(f"SELECT match_id mid, book, k1, k2, total, total_unit, k_over, k_under, {first} first FROM ms_odds WHERE k1 > 1 AND k2 > 1", con)
        return o[o.book.isin(BOOKS)], read_stats(con, have)


def days_of(m: pd.DataFrame) -> np.ndarray:
    """Day number of every match: the real date where it is known, otherwise the usual day of the round. Rounds of one event
    follow each other, so that nobody plays a later round before an earlier one."""
    start = (pd.to_datetime(m.start) - pd.Timestamp("2017-01-01")).dt.days.to_numpy()
    main, last_q = (m.draw == "M").to_numpy(), m.key.map(m[m.draw == "Q"].groupby("key")["round"].max()).fillna(0).to_numpy()
    usual = np.where(main, m.round_name.map(USUAL_DAY).fillna(2), np.where(m.round_name == "Qualifying final", np.where(last_q >= 3, 1, 0), np.where(m["round"] == 1, -1, 0)))
    known = (pd.to_datetime(m.date, errors="coerce") - pd.Timestamp("2017-01-01")).dt.days.to_numpy(float)
    known = np.where((known - start >= -8) & (known - start <= 16), known, np.nan)
    middle = pd.Series(known).groupby([m.key.to_numpy(), m.ro.to_numpy()]).transform("median").to_numpy()
    day = np.where(np.isfinite(known), known, np.where(np.isfinite(middle), np.ceil(middle), start + usual)).astype(int)
    order = np.lexsort((m.mid.to_numpy(), m.ro.to_numpy(), m.key.to_numpy()))
    event, last = None, {}
    for i, k, p, q in zip(order, m.key.to_numpy()[order], m.p1.to_numpy()[order], m.p2.to_numpy()[order]):
        if k != event:
            event, last = k, {}
        day[i] = last[p] = last[q] = max(day[i], last.get(p, -9999), last.get(q, -9999))
    return day


def season_table(draws: list[Path], prices: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One row per match in the order of the source (p1, p2), and the players."""
    read = [read_draws(p) for p in draws]
    m = pd.concat([r[0] for r in read], ignore_index=True).drop_duplicates("mid", keep="last").reset_index(drop=True)
    players = pd.concat([r[1] for r in read], ignore_index=True).drop_duplicates("pid", keep="last").reset_index(drop=True)
    got = [read_prices(p) for p in prices]
    stats = pd.concat([r[2] for r in read] + [g[1] for g in got], ignore_index=True).drop_duplicates(["mid", "pid"], keep="last")
    odds = pd.concat([g[0] for g in got], ignore_index=True) if got else pd.DataFrame()
    m["women"] = m.key.str[0].isin(["W", "T"]).astype("int8")
    players["women"] = players.pid.map(pd.concat([m[["p1", "women"]].rename(columns={"p1": "p"}), m[["p2", "women"]].rename(columns={"p2": "p"})]).drop_duplicates("p").set_index("p").women)
    m["ro"] = m.round_name.map(ROUNDS).fillna(5).astype("int8")
    m["q"] = (m.draw == "Q").astype("int8")
    m["level"] = m.cat.map(level_of).astype("int16")
    surface = m.surface.fillna("Hard").str.title()
    m["surf"] = np.select([surface == "Clay", surface == "Grass", surface == "Carpet", m.roof == "Indoor"], [CLAY, GRASS, CARPET, INDOOR], HARD).astype("int8")
    m["day"] = days_of(m).astype("int32")
    m["start_day"] = (pd.to_datetime(m.start) - pd.Timestamp("2017-01-01")).dt.days.astype("int32")
    m["wo"] = (m.note == "WO").astype("int8")
    m["ret"] = m.note.isin(["RET", "DEF"]).astype("int8")
    known = (m.winner == m.p1) | (m.winner == m.p2)
    m["done"] = (known & ((m.score.fillna("") != "") | (m.wo == 1))).astype("int8")
    won1 = (m.winner == m.p1).to_numpy()
    s = np.array([read_score(x) for x in m.score], dtype="int16").reshape(len(m), 6)
    m["y"] = won1.astype("int8")
    for name, w, l in (("g", 0, 1), ("s", 2, 3)):
        m[name + "1"], m[name + "2"] = np.where(won1, s[:, w], s[:, l]), np.where(won1, s[:, l], s[:, w])
    m["ties"], m["short"] = s[:, 4], s[:, 5]
    x = stats.set_index(["mid", "pid"])
    for side in ("1", "2"):
        z = x.reindex(pd.MultiIndex.from_arrays([m.mid, m["p" + side]]))
        m["sp" + side], m["sw" + side] = z.spp.to_numpy("float32"), (z.fsw.to_numpy("float32") + z.ssw.to_numpy("float32"))
    for book, tag in BOOKS.items():
        o = odds[odds.book == book].drop_duplicates("mid", keep="last").set_index("mid").reindex(m.mid) if len(odds) else pd.DataFrame(index=m.mid, columns=["k1", "k2", "total", "total_unit", "k_over", "k_under", "first"])
        turned = (pd.to_numeric(o["first"], errors="coerce").notna() & (o["first"].to_numpy() != m.p1.to_numpy())).to_numpy()       # the source has the players the other way round
        k1, k2 = o.k1.to_numpy("float32"), o.k2.to_numpy("float32")
        m[tag + "1"], m[tag + "2"] = np.where(turned, k2, k1), np.where(turned, k1, k2)
        games = (o.total_unit == "games").to_numpy()
        for c in ("total", "k_over", "k_under"):
            m[f"{tag}_{c}"] = np.where(games, pd.to_numeric(o[c], errors="coerce"), np.nan).astype("float32")
    keep = ["mid", "key", "event", "women", "tour", "cat", "level", "nation", "city", "surf", "start", "start_day", "q", "ro", "round_name", "day", "status", "done", "wo", "ret", "p1", "p2", "y", "g1", "g2", "s1", "s2",
            "ties", "short", "seed1", "seed2", "entry1", "entry2", "score", "sp1", "sw1", "sp2", "sw2"] + [t + c for t in BOOKS.values() for c in ("1", "2", "_total", "_k_over", "_k_under")]
    return m[keep], players


# ---------------------------------------------------------------- all seasons
def old_season(files: Files, year: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Table of a season that will not change any more: read once and kept as a small file."""
    matches, people = (PAST / f"season-{year}-v{VERSION}.{x}" for x in ("matches", "players"))
    if not (matches.exists() and people.exists()):
        places = [FINISHED, CURRENT]
        draws = [files.get(f"{n}-{year}.db", places, PAST, must=True) for n in ("api", "itf")]
        prices = [p for n in ("odds", "itfodds") if (p := files.get(f"{n}-{year}.db", places, PAST, must=year >= 2019))]
        m, players = season_table(draws, prices)
        m.to_parquet(matches, index=False)
        players.to_parquet(people, index=False)
        for p in {*draws, *prices}:
            p.unlink(missing_ok=True)
            p.with_name(p.name + ".json").unlink(missing_ok=True)
    return pd.read_parquet(matches), pd.read_parquet(people)


def recent_seasons(files: Files, now: datetime) -> tuple[pd.DataFrame, pd.DataFrame]:
    """This season and the last one in one table, because around New Year the live file holds matches of both. Matches that
    were known at the last refresh stay, whatever happens to the files."""
    draws, prices = [], []
    for year in (now.year - 1, now.year):
        # last year's files still get late corrections, a look twice a day is enough; this year's appear during January
        age, must = (timedelta(hours=12), True) if year < now.year else (None, now.month > 1)
        draws += [files.get(f"api-{year}.db", [CURRENT, FINISHED], NOW, age, must), files.get(f"itf-{year}.db", [FINISHED], NOW, timedelta(hours=12))]
        prices += [files.get(f"{n}-{year}.db", [CURRENT, FINISHED], NOW, age, must) for n in ("odds", "itfodds")]
    draws.append(files.get("tennis.db", [CURRENT], NOW, must=True))
    m, players = season_table([p for p in draws if p], [p for p in prices if p])
    kept = [NOW / f"recent-v{VERSION}.{x}" for x in ("matches", "players")]
    if all(p.exists() for p in kept):
        old, people = (pd.read_parquet(p) for p in kept)
        lost = old[(old.done == 1) & ~old.mid.isin(m.mid) & (old.start >= f"{now.year - 2}-12-20")]
        if len(lost):
            LOG.warning("%s matches are no longer in the files and are taken from the last refresh", len(lost))
            m = pd.concat([m, lost], ignore_index=True)
            players = pd.concat([players, people[people.pid.isin({*lost.p1, *lost.p2}) & ~people.pid.isin(players.pid)]], ignore_index=True)
    m.to_parquet(kept[0], index=False)
    players.to_parquet(kept[1], index=False)
    return m, players


def join_players(players: pd.DataFrame, extra: dict[int, int]) -> dict[int, int]:
    """The tours and the ITF number players differently. One person gets one number: the ITF's, found by name, nation and sex,
    where this is unambiguous; `extra` holds other spellings of the same person."""
    p = players.dropna(subset=["women"]).copy()
    p["k"] = [f"{int(w)}|{name_key(n)}|{(c or '').upper()}" for w, n, c in zip(p.women, p.name, p.nat)]
    tour = p.pid >= 700_000_000_000
    itf = p[~tour].groupby("k").pid.agg(["nunique", "first"])
    same = itf[itf["nunique"] == 1]["first"].to_dict()
    out = {int(i): int(same[k]) for i, k in zip(p.pid[tour], p.k[tour]) if k in same}
    return {**extra, **out}


def load(now: datetime | None = None, first: int = FIRST_SEASON, merges: dict[int, int] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """All matches with two known players, oldest first, and the players. A match without a result has done = 0."""
    now = now or utcnow()
    files = Files()
    parts = [old_season(files, year) for year in range(first, now.year - 1)] + [recent_seasons(files, now)]
    m = pd.concat([p[0] for p in parts], ignore_index=True).drop_duplicates("mid", keep="last")
    players = pd.concat([p[1] for p in parts], ignore_index=True).drop_duplicates("pid", keep="last")
    ids = join_players(players, merges if merges is not None else extra_merges(files))
    for c in ("p1", "p2"):
        m[c] = m[c].map(lambda x: ids.get(int(x), int(x))).astype("int64")
    m = m[m.p1 != m.p2].sort_values(["day", "start_day", "ro", "mid"], kind="stable").reset_index(drop=True)
    players = players[~players.pid.isin(ids)].reset_index(drop=True)
    LOG.info("Archive: %s matches, %s without a result, %s players", len(m), int((m.done == 0).sum()), len(players))
    return m, players


def extra_merges(files: Files) -> dict[int, int]:
    try:
        path = files.get("player_merges.json", [MERGES], NOW, timedelta(hours=24))
    except ArchiveError as exc:
        LOG.warning("%s", exc)
        return {}
    return {int(p["api_id"]): int(p["itf_id"]) for p in json.loads(path.read_text(encoding="utf-8")).get("pairs", [])} if path else {}


def newest(now: datetime) -> datetime | None:
    """When the live file was last written, as its server says."""
    text = (read_json(NOW / "tennis.db.json", {}) or {}).get("modified")
    return parsedate_to_datetime(text) if text else None


__all__ = ["ArchiveError", "load", "newest", "day_number", "HARD", "INDOOR", "CLAY", "GRASS", "CARPET"]
