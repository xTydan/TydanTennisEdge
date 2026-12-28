"""Bookmakers' prices for coming tennis matches: who wins.

Only pages that answer everybody are read, without keys, logins or detours around protections: the public offers of three
Polish bookmakers where one can bet (Superbet, LV BET, Etoto), and Unibet and Pinnacle to compare with. Pinnacle has the lowest
margin and the best informed prices, so it says most about the real chance.

    python -m tennisedge.odds        prints what every source offers at the moment
"""
from __future__ import annotations

import logging
import re
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from .common import LOG, USER_AGENT, clean, iso, parse_time, utcnow

TIMEOUT = 40


class OddsError(RuntimeError):
    pass


@dataclass(frozen=True)
class Book:
    key: str
    name: str
    polish: bool                    # licensed in Poland: one can bet there, 12% tax on the stake
    url: str


BOOKS = {b.key: b for b in (
    Book("superbet", "Superbet", True, "https://superbet.pl/zaklady-bukmacherskie/tenis"),
    Book("lvbet", "LV BET", True, "https://lvbet.pl/pl/zaklady-bukmacherskie/tenis"),
    Book("etoto", "Etoto", True, "https://www.etoto.pl/zaklady-bukmacherskie/tenis"),
    Book("unibet", "Unibet", False, "https://www.unibet.com/betting/sports/filter/tennis"),
    Book("pinnacle", "Pinnacle", False, "https://www.pinnacle.com/en/tennis/matchups/"),
)}


@dataclass
class Quote:
    book: str
    home: str
    away: str
    starts: datetime
    k1: float                       # price of the first player
    k2: float
    event: str = ""
    id: str = ""


def quote(book: str, home: Any, away: Any, starts: Any, k1: Any, k2: Any, event: Any = "", id: Any = "") -> Quote | None:
    """A quote that makes sense, or nothing: two single players, two prices above 1 with a margin between -3% and 25%."""
    home, away = (re.sub(r"\s+", " ", str(x or "").replace("\xa0", " ")).strip() for x in (home, away))
    at = starts if isinstance(starts, datetime) else parse_time(starts)
    try:
        a, b = float(k1), float(k2)
    except (TypeError, ValueError):
        return None
    if not home or not away or not at or "/" in home + away or "&" in home + away or not (a > 1 and b > 1) or not 0.97 <= 1 / a + 1 / b <= 1.25:
        return None
    return Quote(book, home, away, at, round(a, 3), round(b, 3), str(event or ""), str(id or ""))


# ---------------------------------------------------------------- reading
class Web:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json", "Accept-Language": "pl,en;q=0.8"})
        self.last: Any = None                                                # the newest answer, see read_all

    def json(self, url: str, **params: Any) -> Any:
        error: Any = None
        for wait in (0, 4):
            time.sleep(wait)
            try:
                r = self.session.get(url, params=params or None, timeout=TIMEOUT)
                if r.status_code in (401, 403, 429):
                    raise OddsError(f"HTTP {r.status_code}")                 # they do not want us: no second try
                r.raise_for_status()
                self.last = r.json()
                return self.last
            except (requests.RequestException, ValueError) as exc:
                error = exc
        raise OddsError(type(error).__name__ + (f" {error.response.status_code}" if getattr(error, "response", None) is not None else ""))


def superbet(web: Web, now: datetime, until: datetime) -> list[Quote]:
    stamp = "%Y-%m-%d %H:%M:%S"
    d = web.json("https://production-superbet-offer-pl.freetls.fastly.net/v2/pl-PL/events/by-date", currentStatus="active", offerState="prematch", sportId=2,
                 startDate=now.strftime(stamp), endDate=until.strftime(stamp))
    return parse_superbet(d)


def parse_superbet(d: Any) -> list[Quote]:
    out = []
    for e in (d or {}).get("data") or []:
        names = str(e.get("matchName") or "").split("·")
        price = {str(o.get("code")): o.get("price") for o in e.get("odds") or [] if str(o.get("marketName") or "").lower().startswith("zwyci") and o.get("status", "active") == "active"}
        if len(names) == 2:
            out.append(quote("superbet", *names, e.get("utcDate") or e.get("matchDate"), price.get("1"), price.get("2"), id=e.get("eventId")))
    return [q for q in out if q]


def kambi(web: Web, now: datetime, until: datetime) -> list[Quote]:
    return parse_kambi(web.json("https://eu-offering-api.kambicdn.com/offering/v2018/ub/listView/tennis/all/all/all/matches.json", lang="en_GB", market="GB", client_id=2, channel_id=1, useCombined="true"))


def parse_kambi(d: Any) -> list[Quote]:
    out = []
    for x in (d or {}).get("events") or []:
        e = x.get("event") or {}
        if e.get("state") not in (None, "NOT_STARTED"):
            continue
        for offer in x.get("betOffers") or []:
            if (offer.get("betOfferType") or {}).get("id") != 2:             # 2 = who wins the match
                continue
            price = {o.get("type"): (o.get("odds") or 0) / 1000 for o in offer.get("outcomes") or [] if o.get("status", "OPEN") == "OPEN"}
            out.append(quote("unibet", e.get("homeName"), e.get("awayName"), e.get("start"), price.get("OT_ONE"), price.get("OT_TWO"), e.get("group"), e.get("id")))
            break
    return [q for q in out if q]


def decimal(american: Any) -> float | None:
    a = float(american or 0)
    return None if abs(a) < 100 else 1 + (a / 100 if a > 0 else 100 / -a)


def pinnacle(web: Web, now: datetime, until: datetime) -> list[Quote]:
    base = "https://guest.api.arcadia.pinnacle.com/0.1/sports/33/"
    return parse_pinnacle(web.json(base + "matchups", withSpecials="false", brandId=0), web.json(base + "markets/straight", primaryOnly="false", withSpecials="false"))


def parse_pinnacle(matchups: Any, markets: Any) -> list[Quote]:
    price = {}
    for x in markets or []:
        if x.get("type") == "moneyline" and x.get("period") == 0 and x.get("status", "open") == "open":
            price[x.get("matchupId")] = {p.get("designation"): decimal(p.get("price")) for p in x.get("prices") or []}
    out = []
    for e in matchups or []:
        if e.get("type") != "matchup" or e.get("parentId") or e.get("isLive") or e.get("id") not in price:
            continue
        side = {p.get("alignment"): p.get("name") for p in e.get("participants") or []}
        out.append(quote("pinnacle", side.get("home"), side.get("away"), e.get("startTime"), price[e["id"]].get("home"), price[e["id"]].get("away"), (e.get("league") or {}).get("name"), e["id"]))
    return [q for q in out if q]


WINNER = re.compile(r"^(zwyci[eę]zca( meczu| spotkania)?|wynik( meczu)?|mecz|kto wygra( mecz)?|match winner|winner|1-2|12)$", re.I)


def etoto(web: Web, now: datetime, until: datetime) -> list[Quote]:
    return parse_etoto(web.json("https://api.etoto.pl/rest/market/categories/multi/5/events", gamesClass="major"))


def parse_etoto(d: Any) -> list[Quote]:
    out = []
    for e in (d or {}).get("data") or []:
        names = str(e.get("eventName") or "").split(" - ")
        if len(names) != 2 or not e.get("eventStart"):
            continue
        for g in e.get("eventGames") or []:
            o = g.get("outcomes") or []
            if len(o) == 2 and WINNER.match(str(g.get("gameName") or "").strip()):
                at = datetime.fromtimestamp(e["eventStart"] / 1000, timezone.utc)
                out.append(quote("etoto", *names, at, o[0].get("outcomeOdds"), o[1].get("outcomeOdds"), e.get("category3Name"), e.get("eventId")))
                break
    return [q for q in out if q]


def lvbet(web: Web, now: datetime, until: datetime) -> list[Quote]:
    return parse_lvbet(web.json("https://offer.lvbet.pl/client-api/v5/matches", is_live="false", sports_groups_ids=4))


def parse_lvbet(d: Any) -> list[Quote]:
    out = []
    first = lambda v: v[0] if isinstance(v, list) and v else v  # noqa: E731
    for e in d or []:
        markets = e.get("primary_column_markets") or e.get("markets") or e.get("primary_markets") or []
        for g in markets:
            s = g.get("selections") or []
            if len(s) == 2 and WINNER.match(str(g.get("name") or "").strip()):
                out.append(quote("lvbet", first(e.get("home")), first(e.get("away")), e.get("date"), *((x.get("rate") or {}).get("decimal") for x in s), id=e.get("match_id")))
                break
    return [q for q in out if q]


SOURCES: dict[str, Callable[[Web, datetime, datetime], list[Quote]]] = {"superbet": superbet, "lvbet": lvbet, "etoto": etoto, "unibet": kambi, "pinnacle": pinnacle}


def shape(x: Any, depth: int = 5) -> str:
    """The form of an answer without its content."""
    if isinstance(x, dict):
        return "{" + ", ".join(f"{k}: {shape(v, depth - 1)}" for k, v in list(x.items())[:30]) + "}" if depth else "{...}"
    if isinstance(x, list):
        return f"[{len(x)} x {shape(x[0], depth - 1)}]" if x and depth else f"[{len(x)}]"
    return type(x).__name__


def market_names(x: Any) -> Counter[str]:
    """How the markets in an answer are called, whatever its form."""
    out: Counter[str] = Counter()
    if isinstance(x, dict):
        if any(isinstance(x.get(k), list) for k in ("outcomes", "selections", "prices")):
            out[str(next((x[k] for k in ("gameName", "marketName", "name", "type") if x.get(k)), "?"))[:40]] += 1
        x = list(x.values())
    for v in x if isinstance(x, list) else []:
        if isinstance(v, (dict, list)):
            out += market_names(v)
    return out


def read_all(now: datetime, ahead: timedelta = timedelta(hours=60)) -> tuple[dict[str, list[Quote]], dict[str, str]]:
    """Quotes of matches that have not started, per bookmaker, and what went wrong per bookmaker."""
    web, quotes, errors = Web(), {}, {}
    for key, read in SOURCES.items():
        try:
            got = [q for q in read(web, now, now + ahead) if now - timedelta(minutes=30) <= q.starts <= now + ahead]
            quotes[key] = got
            if not got:
                errors[key] = "brak kursów"
                LOG.info("%s answers in this form: %s; markets: %s", key, shape(web.last)[:900], dict(market_names(web.last).most_common(12)))
        except OddsError as exc:
            errors[key] = str(exc)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:             # the page has changed its form
            LOG.exception("%s", key)
            errors[key] = f"inny format danych ({type(exc).__name__})"
        LOG.info("%s: %s quotes%s", key, len(quotes.get(key, [])), f", {errors[key]}" if key in errors else "")
    return quotes, errors


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    quotes, _ = read_all(utcnow())
    for key, got in quotes.items():
        for q in got[:4]:
            print(f"{key:9s} {iso(q.starts)} {q.home} - {q.away}  {clean(q.k1, 2)} / {clean(q.k2, 2)}  {q.event}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
