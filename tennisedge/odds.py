"""Bookmakers' prices for coming tennis matches: who wins.

Only pages that answer everybody are read, without keys, logins or detours around protections: the public offers of four Polish
bookmakers where one can bet (Superbet, LV BET, Betfan, Etoto), and Unibet and Pinnacle to compare with. Pinnacle has the
lowest margin and the best informed prices, so it says most about the real chance.

    python -m tennisedge.odds        prints what every source offers at the moment
"""
from __future__ import annotations

import logging
import re
import time
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from .common import LOG, USER_AGENT, clean, iso, parse_time, same_person, utcnow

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
    Book("betfan", "Betfan", True, "https://betfan.pl/lista-zakladow"),
    Book("etoto", "Etoto", True, "https://www.etoto.pl/tenis/"),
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


def prices(outcomes: list[tuple[Any, Any]], home: Any, away: Any) -> tuple[Any, Any]:
    """Prices of home and away. The order of the outcomes counts, unless their names say that it is the other way round."""
    if len(outcomes) != 2:
        return None, None
    (first, k1), (second, k2) = outcomes
    turned = str(first).strip() == "2" and str(second).strip() == "1" or same_person(first, away) and same_person(second, home) and not (same_person(first, home) and same_person(second, away))
    return (k2, k1) if turned else (k1, k2)


def dicts(x: Any) -> Iterator[dict[str, Any]]:
    """All objects in an answer, however deep they lie."""
    if isinstance(x, dict):
        yield x
        x = list(x.values())
    for v in x if isinstance(x, list) else []:
        if isinstance(v, (dict, list)):
            yield from dicts(v)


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
                if 400 <= r.status_code < 500:                               # they do not want us, or not this question: no second try
                    LOG.info("%s: HTTP %s %s", url, r.status_code, re.sub(r"\s+", " ", r.text)[:300])
                    raise OddsError(f"HTTP {r.status_code}")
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


WINNER = re.compile(r"^(zwyci[eę]zca( meczu| spotkania)?|wynik( meczu)?|mecz|kto wygra( mecz)?|(match )?(winner|result)|1-2|12)$", re.I)


def etoto(web: Web, now: datetime, until: datetime) -> list[Quote]:
    base = "https://api.etoto.pl/rest/market/categories"
    groups = tennis_groups(web.json(base))
    LOG.info("etoto groups: %s", groups)
    return parse_games("etoto", web.json(f"{base}/multi/{','.join(map(str, groups)) or 5}/events", gamesClass="major"))


def betfan(web: Web, now: datetime, until: datetime) -> list[Quote]:
    base = "https://api-v2.betfan.pl/api/v1/market/categories/"
    groups = tennis_groups(web.json(base + "all"))
    LOG.info("betfan groups: %s", groups)
    out, answers = [], []
    for number in groups:
        answers.append(web.json(f"{base}{number}/events"))
        out += parse_games("betfan", answers[-1])
    web.last = answers or web.last
    return out


def tennis_groups(tree: Any) -> dict[int, str]:
    """Numbers and names of the ITF groups, or of all tennis groups when none is called so."""
    nodes = [c for c in dicts(tree) if c.get("categoryId") and c.get("categoryName")]
    root = next((c for c in nodes if str(c["categoryName"]).strip().lower() == "tenis"), None)
    if not root:
        return {}
    up = ("parentCategory", "parentId", "parentCategoryId")
    kids = root.get("children") or [c for c in nodes if any(c.get(k) == root["categoryId"] for k in up)]
    itf = [c for c in kids if re.search(r"\bitf\b", str(c["categoryName"]), re.I)]
    return dict([(int(c["categoryId"]), str(c["categoryName"])) for c in itf or kids][:10])


def parse_games(book: str, d: Any) -> list[Quote]:
    """Etoto and Betfan have the same software: events with two participants and games, games with outcomes."""
    out = []
    for e in dicts(d):
        games = e.get("eventGames") or e.get("games")
        if not e.get("eventStart") or not isinstance(games, list) or e.get("isLive"):
            continue
        people = sorted((p for p in e.get("participants") or [] if isinstance(p, dict)), key=lambda p: p.get("number") or 0)
        names = [n for p in people if (n := p.get("participantName") or p.get("name"))]
        if len(names) != 2:
            names = str(e.get("eventName") or "").split(" - ")
        game = next((g for g in games if len(g.get("outcomes") or []) == 2 and WINNER.match(str(g.get("gameName") or "").strip())), None)
        if len(names) == 2 and game:
            at = e["eventStart"]
            at = datetime.fromtimestamp(at / 1000, timezone.utc) if isinstance(at, (int, float)) else at
            out.append(quote(book, *names, at, *prices([(o.get("outcomeName"), o.get("outcomeOdds")) for o in game["outcomes"]], *names), e.get("category3Name") or e.get("categoryName"), e.get("eventId")))
    return [q for q in out if q]


def lvbet(web: Web, now: datetime, until: datetime) -> list[Quote]:
    base, day = "https://offer.lvbet.pl/client-api/", "%Y-%m-%d %H:%M"
    for version in ("v5", "v4"):
        try:
            d = web.json(f"{base}{version}/matches/competition-view/", lang="pl", sports_groups_ids=4, date_from=now.strftime(day), date_to=until.strftime(day))
            LOG.info("lvbet %s: %s; markets: %s", version, shape(d)[:700], dict(market_names(d).most_common(8)))
            got = parse_lvbet(d.get("matches"), d.get("primary_column_markets"))
            if got:
                return got
        except (OddsError, AttributeError) as exc:
            LOG.info("lvbet %s: %s", version, exc)
    matches = [e for e in web.json(base + "v5/matches", is_live="false", sports_groups_ids=4) or [] if e.get("home") and e.get("away") and (parse_time(e.get("date")) or until) < until]
    ids = [e["match_id"] for e in matches]
    LOG.info("lvbet: %s matches, %s", len(ids), [(e["match_id"], *e["home"], *e["away"], e["date"]) for e in matches[:3]])
    markets = []
    for address, more in (("v5/markets/search/", {}), ("v5/matches/primary-column-markets/", {}), ("v5/matches/primary-column-markets/", dict(lang="pl", country="pl"))):
        try:
            markets = web.json(base + address, matches_ids=ids[:20], **more) or []
            LOG.info("lvbet %s: %s; markets: %s", address, shape(markets)[:700], dict(market_names(markets).most_common(8)))
            if parse_lvbet(matches, markets):
                break
        except OddsError as exc:
            LOG.info("lvbet %s: %s", address, exc)
    return parse_lvbet(matches, markets)


def parse_lvbet(matches: Any, markets: Any) -> list[Quote]:
    first = lambda v: v[0] if isinstance(v, list) and v else v  # noqa: E731
    winner: dict[Any, list[tuple[Any, Any]]] = {}
    for g in markets or []:
        s = g.get("selections") or []
        if len(s) == 2 and any(WINNER.match(str(g.get(k) or "").strip()) for k in ("name", "label")) and (g.get("state") or {}).get("status", "open") == "open":
            winner.setdefault(g.get("match_id"), [(x.get("name") or x.get("label"), (x.get("rate") or {}).get("decimal")) for x in s])
    out = []
    for e in matches or []:
        names = first(e.get("home")), first(e.get("away"))
        out.append(quote("lvbet", *names, e.get("date"), *prices(winner.get(e.get("match_id"), []), *names), id=e.get("match_id")))
    return [q for q in out if q]


SOURCES: dict[str, Callable[[Web, datetime, datetime], list[Quote]]] = {"superbet": superbet, "lvbet": lvbet, "betfan": betfan, "etoto": etoto, "unibet": kambi, "pinnacle": pinnacle}


def shape(x: Any, depth: int = 5) -> str:
    """The form of an answer without its content."""
    if isinstance(x, dict):
        return "{" + ", ".join(f"{k}: {shape(v, depth - 1)}" for k, v in list(x.items())[:30]) + "}" if depth else "{...}"
    if isinstance(x, list):
        return f"[{len(x)} x {shape(x[0], depth - 1)}]" if x and depth else f"[{len(x)}]"
    return type(x).__name__


def market_names(x: Any) -> Counter[str]:
    """How the markets in an answer are called, whatever its form."""
    names = ("gameName", "marketName", "name", "type")
    return Counter(str(next((d[k] for k in names if d.get(k)), "?"))[:40] for d in dicts(x) if any(isinstance(d.get(k), list) for k in ("outcomes", "selections", "prices")))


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
