"""Which draw match does a bookmaker's quote belong to? Both players must be the same, so spelling may differ freely."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
from statistics import median
from typing import Any

import pandas as pd

from .common import LOG, iso, name_key, same_person, words
from .odds import Quote


def link(quotes: dict[str, list[Quote]], coming: pd.DataFrame, names: dict[int, str]) -> tuple[dict[int, list[dict[str, Any]]], list[Quote]]:
    """Quotes of every coming match in the order of the draw (k1 is the price of its first player), and quotes without a match."""
    by_word: dict[str, set[int]] = defaultdict(set)
    pairs = {}
    for r in coming.itertuples():
        pairs[r.mid] = (names.get(r.p1, ""), names.get(r.p2, ""))
        for n in pairs[r.mid]:
            for w in words(n):
                by_word[w].add(r.mid)
    people = Known(names)
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    left = []
    for book, got in quotes.items():
        for q in got:
            near = [set().union(*(by_word.get(w, set()) for w in words(n))) for n in (q.home, q.away)]
            near = near[0] & near[1] or near[0] | near[1]
            hits = find(q, near, pairs, same_person)
            if len(hits) > 1:                                    # two draws with such a pair: only the exact spelling decides
                exact = [h for h in hits if {name_key(q.home), name_key(q.away)} == {name_key(n) for n in pairs[h[0]]}]
                hits = exact if len(exact) == 1 else []
            elif not hits:
                hits = [h for h in find(q, near, pairs, people.maybe_same) if any(set(words(x)) == set(words(y)) for x in (q.home, q.away) for y in pairs[h[0]])]
                hits = hits if len(hits) == 1 else []
            if not hits:
                left.append(q)
            elif all(o["book"] != book for o in out[hits[0][0]]):
                mid, k1, k2 = hits[0]
                out[mid].append(dict(book=book, k1=k1, k2=k2, starts=q.starts, id=q.id))
    return dict(out), left


def find(q: Quote, near: set[int], pairs: dict[int, tuple[str, str]], same: Callable[[str, str], bool]) -> list[tuple[int, float, float]]:
    """Matches of this pair, with the prices in the order of the draw."""
    hits = []
    for mid in near:
        a, b = pairs[mid]
        if same(q.home, a) and same(q.away, b):
            hits.append((mid, q.k1, q.k2))
        elif same(q.home, b) and same(q.away, a):
            hits.append((mid, q.k2, q.k1))
    return hits


class Known:
    """People change their surname, and bookmakers and the ITF learn about it at different times. A name nobody in the archive has
    may stand for a player with the same first name, as long as the opponent is exactly the same person (see link)."""

    def __init__(self, names: dict[int, str]) -> None:
        self.by_word: dict[str, list[str]] = defaultdict(list)
        for n in names.values():
            for w in words(n):
                self.by_word[w].append(n)

    def maybe_same(self, quoted: str, drawn: str) -> bool:
        if same_person(quoted, drawn):
            return True
        first, other = words(" ".join(reversed(quoted.split(",", 1)))), words(drawn)
        return len(first) > 1 and len(other) > 1 and len(first[0]) > 3 and first[0] == other[0] and not any(same_person(quoted, n) for w in first[1:] for n in self.by_word.get(w, ()))


def start_time(offers: list[dict[str, Any]], now: datetime) -> datetime | None:
    """Bookmakers sometimes keep an old time for a while; the middle one of the times that lie ahead is the safest."""
    times = sorted(o["starts"] for o in offers)
    ahead = [t for t in times if t > now - timedelta(minutes=15)] or times
    return datetime.fromtimestamp(median(t.timestamp() for t in ahead), tz=times[0].tzinfo).replace(second=0, microsecond=0) if times else None


def turned_books(linked: dict[int, list[dict[str, Any]]], model: dict[int, float]) -> set[str]:
    """Bookmakers whose favourites are mostly the outsiders of the model (`model`: log-odds of the first player). No market is that
    wrong: the two players were mixed up while reading, so nothing of this bookmaker may be used."""
    n: Counter[str] = Counter()
    together: Counter[str] = Counter()
    for mid, offers in linked.items():
        for o in offers if mid in model else []:
            n[o["book"]] += 1
            together[o["book"]] += math.log(o["k2"] / o["k1"]) * model[mid]
    return {b for b in n if n[b] >= 6 and together[b] < 0}


def report_left(left: list[Quote], each: int = 4) -> None:
    """Names that did not fit any draw, for the log: most of them belong to other tours or to draws that are not out yet."""
    seen: Counter[str] = Counter()
    for q in left:
        seen[q.book] += 1
        if seen[q.book] <= each:
            LOG.info("no draw: %s %s %s - %s (%s)", q.book, iso(q.starts), q.home, q.away, q.event)
    LOG.info("quotes without a draw: %s", dict(seen))
