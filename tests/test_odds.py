"""Reading bookmakers' answers (shortened and with invented names) and finding the right match for them."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from tennisedge import fixtures, odds

NOW = datetime(2026, 12, 28, 18, 0, tzinfo=timezone.utc)
LATER = "2026-12-29T10:00:00Z"


def test_a_quote_must_make_sense():
    assert odds.quote("x", "Ada Berg", "Bea Costa", LATER, 1.5, 2.6)
    for bad in (("Ada Berg", "Bea Costa", LATER, 1.5, None), ("Ada Berg", "", LATER, 1.5, 2.6), ("A Berg/C Dahl", "B Costa/E Fabre", LATER, 1.5, 2.6), ("Ada Berg", "Bea Costa", None, 1.5, 2.6),
                ("Ada Berg", "Bea Costa", LATER, 1.0, 9.0), ("Ada Berg", "Bea Costa", LATER, 3.0, 2.9), ("Ada Berg", "Bea Costa", LATER, 1.2, 1.3)):
        assert odds.quote("x", *bad) is None


def test_superbet():
    e = dict(eventId=1, matchName="Ada Berg·Bea Costa", matchDate="2026-12-29 10:00:00", utcDate=LATER, odds=[dict(code="1", price=1.29, marketName="Zwycięzca"), dict(code="2", price=3.0, marketName="Zwycięzca")])
    q, = odds.parse_superbet(dict(data=[e, e | dict(odds=[]), e | dict(matchName="A Berg/C Dahl·B Costa/E Fabre")]))
    assert (q.home, q.away, q.k1, q.k2, q.starts.hour) == ("Ada Berg", "Bea Costa", 1.29, 3.0, 10)


def test_kambi():
    offer = dict(betOfferType=dict(id=2), outcomes=[dict(type="OT_TWO", odds=2500, status="OPEN"), dict(type="OT_ONE", odds=1500, status="OPEN")])
    e = dict(event=dict(id=5, homeName="Berg, Ada", awayName="Costa, Bea", start=LATER, state="NOT_STARTED", group="ITF"), betOffers=[dict(betOfferType=dict(id=6), outcomes=[]), offer])
    q, = odds.parse_kambi(dict(events=[e, e | dict(event=e["event"] | dict(state="STARTED"))]))
    assert (q.k1, q.k2, q.book) == (1.5, 2.5, "unibet")


def test_pinnacle():
    league = dict(name="ITF Women Town")
    people = [dict(alignment="away", name="Bea Costa"), dict(alignment="home", name="Ada Berg")]
    base = dict(id=7, type="matchup", startTime=LATER, league=league, participants=people, parentId=None, isLive=False)
    prices = [dict(matchupId=7, type="moneyline", period=0, status="open", prices=[dict(designation="home", price=-150), dict(designation="away", price=130)]),
              dict(matchupId=7, type="moneyline", period=1, prices=[dict(designation="home", price=-110), dict(designation="away", price=-110)]), dict(matchupId=8, type="spread", period=0, prices=[])]
    q, = odds.parse_pinnacle([base, base | dict(id=8), base | dict(id=7, isLive=True), base | dict(id=7, parentId=3)], prices)
    assert q.home == "Ada Berg" and q.k1 == pytest.approx(1.667, abs=1e-3) and q.k2 == 2.3
    assert odds.decimal(None) is None and odds.decimal(100) == 2 and odds.decimal(-200) == 1.5


def test_etoto_and_betfan():
    games = [dict(gameName="Suma gemów", outcomes=[dict(outcomeOdds=1.8), dict(outcomeOdds=1.9)]), dict(gameName="Zwycięzca meczu", outcomes=[dict(outcomeName="1", outcomeOdds=1.4), dict(outcomeName="2", outcomeOdds=2.7)])]
    e = dict(eventId=9, eventName="Berg A. - Costa B.", eventStart=1798538400000, category3Name="ITF", eventGames=games)
    q, = odds.parse_games("etoto", dict(data=[e, e | dict(eventName="ITF - zwycięzca turnieju - Town"), e | dict(isLive=True)]))
    assert (q.home, q.k1, q.k2) == ("Berg A.", 1.4, 2.7) and q.starts.year == 2026
    people = [dict(number=2, participantName="Costa, Bea"), dict(number=1, participantName="Berg, Ada")]
    deep = dict(data=dict(categories=[dict(categoryName="ITF M15 Town", events=[dict(eventId=3, eventStart=LATER, participants=people, games=[dict(gameName="Mecz", outcomes=[dict(outcomeName="Costa, Bea", outcomeOdds=2.7), dict(outcomeName="Berg, Ada", outcomeOdds=1.4)])])])]))
    q, = odds.parse_games("betfan", deep)
    assert (q.book, q.home, q.away, q.k1, q.k2) == ("betfan", "Berg, Ada", "Costa, Bea", 1.4, 2.7)              # the names of the outcomes decide


def test_groups_of_categories():
    kids = [dict(categoryId=399, categoryName="WTA"), dict(categoryId=400, categoryName="ITF Mężczyźni", children=[dict(categoryId=900, categoryName="ITF M15 Town")]), dict(categoryId=401, categoryName="ITF Kobiety")]
    tree = dict(data=dict(categories=[dict(categoryId=1, categoryName="Piłka nożna", children=[]), dict(categoryId=5, categoryName="Tenis", children=kids)]))
    assert odds.tennis_groups(tree) == {400: "ITF Mężczyźni", 401: "ITF Kobiety"}                 # the other tours are left out
    flat = dict(data=[dict(categoryId=5, categoryName="Tenis", parentCategory=0)] + [dict(categoryId=k["categoryId"], categoryName=k["categoryName"], parentCategory=5) for k in kids])
    assert list(odds.tennis_groups(flat)) == [400, 401] and odds.tennis_groups(dict(data=[])) == {}
    assert odds.tennis_groups(dict(data=[dict(categoryId=5, categoryName="Tenis", children=[dict(categoryId=7, categoryName="Tunezja"), dict(categoryId=8, categoryName="UTR [K]")])])) == {7: "Tunezja"}


def test_only_groups_with_matches_are_asked_for():
    asked = []

    class Web(odds.Web):
        def json(self, url, **params):
            asked.append(url)
            names = ("Tunezja", "WTA", "Maroko", "Indie")
            return dict(data=[dict(categoryId=5, categoryName="Tenis", parentCategory=0)] + [dict(categoryId=10 + i, categoryName=n, parentCategory=5, eventsCount=i) for i, n in enumerate(names)]) if url.endswith("tree") else {}
    assert odds.shop("betfan", Web(), "tree", "{}/events", 1) == [] and asked == ["tree", "12/events", "13/events"]
    asked.clear()
    assert odds.shop("etoto", Web(), "tree", "{}/events", 40) == [] and asked == ["tree", "12,13/events"]


def test_lvbet():
    x = dict(match_id="m:1", home=["Ada Berg"], away=["Bea Costa"], date="2026-12-29T10:00:00+00:00")
    market = dict(match_id="m:1", name="Zwycięzca", label="Match Winner", state=dict(status="open"), selections=[dict(name="Ada Berg", rate=dict(decimal=1.45)), dict(name="Bea Costa", rate=dict(decimal="2.65"))])
    q, = odds.parse_lvbet([x, x | dict(match_id="m:2")], [market | dict(name="Suma gemów", label="Total games"), market, market | dict(match_id="m:2", state=dict(status="suspended"))])
    assert (q.home, q.k1, q.k2) == ("Ada Berg", 1.45, 2.65)


def test_order_of_two_prices():
    assert odds.prices([("1", 1.4), ("2", 2.7)], "Ada Berg", "Bea Costa") == (1.4, 2.7) and odds.prices([("2", 2.7), ("1", 1.4)], "Ada Berg", "Bea Costa") == (1.4, 2.7)
    assert odds.prices([("B. Costa", 2.7), ("A. Berg", 1.4)], "Ada Berg", "Bea Costa") == (1.4, 2.7)
    assert odds.prices([("Ada Dahl", 1.4), ("Eva Dahl", 2.7)], "Ada Dahl", "Eva Dahl") == (1.4, 2.7) and odds.prices([], "a", "b") == (None, None)


def test_empty_answers_do_not_break_anything():
    for parse in (odds.parse_superbet, odds.parse_kambi, lambda d: odds.parse_games("etoto", d)):
        assert parse(None) == [] and parse({}) == []
    assert odds.parse_pinnacle(None, None) == [] and odds.parse_lvbet(None, None) == []


def test_one_broken_source_does_not_stop_the_others(monkeypatch):
    good = [odds.quote("unibet", "Ada Berg", "Bea Costa", NOW + timedelta(hours=5), 1.5, 2.5), odds.quote("unibet", "Cleo Dahl", "Dora Eklund", NOW + timedelta(days=9), 1.5, 2.5)]

    def refused(*_):
        raise odds.OddsError("HTTP 403")

    def changed(*_):
        raise KeyError("data")
    monkeypatch.setattr(odds, "SOURCES", dict(superbet=refused, lvbet=changed, etoto=lambda *_: None, unibet=lambda *_: good, pinnacle=lambda *_: []))
    quotes, errors = odds.read_all(NOW)
    assert [q.home for q in quotes["unibet"]] == ["Ada Berg"]                    # the other one is too far away
    assert errors["superbet"] == "HTTP 403" and "KeyError" in errors["lvbet"] and errors["pinnacle"] and "etoto" not in errors       # no ITF matches now is no error


def test_an_unknown_form_is_described_without_its_content():
    x = dict(data=[dict(eventName="Ada - Bea", eventGames=[dict(gameName="Kto wygra", outcomes=[dict(outcomeOdds=1.5)])]), dict(eventName="Cleo - Dora", eventGames=[dict(gameName="Kto wygra", outcomes=[])])])
    assert odds.shape(x) == "{data: [2 x {eventName: str, eventGames: [1 x {gameName: str, outcomes: [1]}]}]}" and "Ada" not in odds.shape(x, 9)
    assert odds.market_names(x) == {"Kto wygra": 2} and odds.shape(None) == "NoneType" and not odds.market_names(None)


# ---------------------------------------------------------------- quotes and draws
NAMES = {1: "Ada Maria Berg", 2: "Bea COSTA", 3: "Cleo Dahl", 4: "Ada Eklund", 5: "Bea Costa-Fabre", 6: "Iga Dahl"}
COMING = pd.DataFrame(dict(mid=[10, 11, 12], p1=[1, 3, 4], p2=[2, 4, 5]))


def q(book, home, away, k1=1.5, k2=2.5, hours=16):
    return odds.quote(book, home, away, NOW + timedelta(hours=hours), k1, k2)


def test_quotes_find_their_match():
    linked, left = fixtures.link(dict(a=[q("a", "Costa, Bea", "Berg, Ada", 2.5, 1.5), q("a", "Iga Dahl", "Ada Eklund")], b=[q("b", "Ada Berg", "Bea Costa"), q("b", "Nobody Known", "Bea Costa")]), COMING, NAMES)
    assert [(o["book"], o["k1"], o["k2"]) for o in linked[10]] == [("a", 1.5, 2.5), ("b", 1.5, 2.5)]       # always in the order of the draw
    assert set(linked) == {10} and {x.home for x in left} == {"Iga Dahl", "Nobody Known"}


def test_a_doubtful_quote_is_left_out():
    twins = pd.DataFrame(dict(mid=[1, 2], p1=[1, 1], p2=[2, 5]))
    linked, left = fixtures.link(dict(a=[q("a", "Ada Berg", "B Costa")]), twins, NAMES)
    assert not linked and len(left) == 1
    linked, _ = fixtures.link(dict(a=[q("a", "Ada Maria Berg", "Bea Costa-Fabre")]), twins, NAMES)
    assert list(linked) == [2]


def test_a_new_surname():
    names = NAMES | {7: "Zuzanna Fabre", 8: "Zuzanna Costa"}
    coming = pd.DataFrame(dict(mid=[20, 21], p1=[1, 3], p2=[7, 4]))
    linked, left = fixtures.link(dict(a=[q("a", "Eklund-Dahl, Zuzanna", "Berg, Ada Maria", 2.5, 1.5)], b=[q("b", "Ada Maria Berg", "Zuzanna Costa")], c=[q("c", "Ada Berg", "Zuzanna Nowa")], d=[q("d", "Ada Maria Berg", "Hana Nowa")]), coming, names)
    assert {k: [(o["book"], o["k1"]) for o in v] for k, v in linked.items()} == {20: [("a", 1.5)]}
    assert {x.book for x in left} == {"b", "c", "d"}         # a known other person; an opponent that is not exactly the same; another first name


def test_a_bookmaker_read_the_wrong_way_round_is_noticed():
    offer = lambda b, z: dict(book=b, k1=1.9 - 0.3 * z, k2=1.9 + 0.3 * z)  # noqa: E731
    model = {i: (1.0 if i % 2 else -1.5) for i in range(8)}
    linked = {i: [offer("good", z), offer("bad", -z)] + ([offer("few", -z)] if i < 3 else []) for i, z in model.items()}
    assert fixtures.turned_books(linked, model) == {"bad"}


def test_start_time():
    offers = [dict(starts=NOW + timedelta(hours=h)) for h in (-20, 10, 10, 12)]
    assert fixtures.start_time(offers, NOW) == NOW + timedelta(hours=10)
    assert fixtures.start_time([], NOW) is None
