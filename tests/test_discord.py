"""New picks on Discord: what is sent, when, and that nothing is sent twice."""
import io
import json
import zipfile
from pathlib import Path

import pytest
import requests

from tennisedge import discord
from tennisedge.common import parse_time

URL = "https://discord.com/api/webhooks/123/secret-part"
NOW = parse_time("2026-12-30T12:00:00Z")

PICK = dict(mid=1, side=1, book="superbet", odds=2.57, fair=0.5031, model=0.5838, market=0.325, ev=0.2931, ev_tax=0.1379, units=3.0, units_tax=2.7, taxed=True, event="W15 Monastir", women=1, surf=0,
            name1="Ke Ren", name2="Mirjana Jovanovic", starts="2026-12-30T18:00:00Z", at="2026-12-30T12:00:00Z", status="pending")
LOST = dict(status="lost", profit=-1.0, profit_tax=-1.0, score="6-1 6-0", starts="2026-12-30T10:00:00Z")


class Answer:
    def __init__(self, code=200, body=None):
        self.status_code, self.body = code, body or {}

    def json(self):
        return self.body


class Channel:
    def __init__(self, *answers):
        self.answers, self.got = list(answers), []

    def __call__(self, url, params, files, timeout):
        a = self.answers.pop(0) if self.answers else Answer()
        if isinstance(a, Exception):
            raise a
        if a.status_code < 300:
            self.got.append((json.loads(files["payload_json"][1]), set(files)))
        return a


def pick(**more):
    return dict(PICK) | more


def book(*picks):
    return dict(version=1, at="2026-12-30T12:00:00Z", picks=list(picks))


def tell(j, channel, **kw):
    return discord.announce(j, URL, NOW, channel, lambda s: None, **kw)


OLD = dict(at="2026-12-29T10:00:00Z")


def test_first_time_old_picks_are_not_announced():
    c, j = Channel(), book(pick(**OLD), pick())
    assert tell(j, c) == 1
    assert len(c.got) == 2 and "powiadomienia działają" in c.got[0][0]["content"] and not c.got[0][0]["embeds"]
    assert "Nowy typ" in c.got[1][0]["content"] and len(c.got[1][0]["embeds"]) == 1
    assert all(x["told"] for x in j["picks"])
    assert tell(j, c) == 0 and len(c.got) == 2


def test_new_pick_comes_with_the_link_to_all():
    c, j = Channel(), book(pick(told="x", **OLD), pick())
    assert tell(j, c) == 1
    body, files = c.got[0]
    assert files == {"payload_json"} and discord.SHEET in body["content"] and body["allowed_mentions"] == {"parse": []}


def test_workbook_and_its_address():
    sheet = zipfile.ZipFile(io.BytesIO(discord.workbook([pick(), pick(**LOST)], NOW))).read("xl/worksheets/sheet1.xml").decode()
    assert sheet.count("<row ") == 4                            # summary, names of the columns, two picks
    page = (Path(discord.__file__).parent.parent / "web" / "app.js").read_text(encoding="utf-8")
    assert discord.SITE + discord.FILE in page                  # the button on the page opens the same file
    assert discord.workbook([], NOW)


def test_many_picks_are_split():
    c, j = Channel(), book(pick(told="x", **OLD), *[pick() for _ in range(12)])
    assert tell(j, c) == 12
    assert [len(b["embeds"]) for b, _ in c.got] == [10, 2] and [discord.SHEET in b["content"] for b, _ in c.got] == [False, True]


def test_started_or_graded_match_is_not_announced():
    c, j = Channel(), book(pick(told="x", **OLD), pick(starts="2026-12-30T11:00:00Z"), pick(**LOST))
    assert tell(j, c) == 0 and not c.got and all(x["told"] for x in j["picks"])


def test_failure_is_tried_again_and_the_address_stays_secret():
    j = book(pick(told="x", **OLD), pick())
    with pytest.raises(discord.DiscordError) as e:
        tell(j, Channel(*[requests.ConnectionError(URL)] * 4))
    assert "secret-part" not in str(e.value) and "told" not in j["picks"][1]
    with pytest.raises(discord.DiscordError):
        tell(j, Channel(Answer(404)))
    c = Channel(Answer(429, {"retry_after": 1}), Answer(500))
    assert tell(j, c) == 1 and len(c.got) == 1


def test_names_cannot_format_or_mention():
    assert discord.plain("@everyone [x](http://a) *b*") == r"\@everyone \[x\]\(http://a\) \*b\*"


@pytest.mark.parametrize("url, ok", [(URL, True), ("https://discordapp.com/api/v10/webhooks/1/a-b_c", True), ("https://example.com/api/webhooks/1/a", False), ("https://discord.gg/abc", False)])
def test_address(url, ok):
    assert bool(discord.WEBHOOK.fullmatch(url)) == ok


def test_without_the_secret_nothing_happens(monkeypatch, tmp_path):
    monkeypatch.delenv("DISCORD_WEBHOOK", raising=False)
    monkeypatch.setattr("sys.argv", ["discord", "--data", str(tmp_path)])
    assert discord.main() == 0 and not list(tmp_path.iterdir())


def test_told_is_saved_for_the_next_refresh(monkeypatch, tmp_path):
    data, kept = tmp_path / "data", tmp_path / "kept"
    discord.write_json(data / "journal.json", book(pick(told="x", **OLD), pick()))
    c = Channel()
    monkeypatch.setenv("DISCORD_WEBHOOK", URL + "\n")
    monkeypatch.setattr("sys.argv", ["discord", "--data", str(data), "--kept", str(kept)])
    monkeypatch.setattr(discord, "utcnow", lambda: NOW)
    monkeypatch.setattr(discord.announce, "__defaults__", (c, lambda s: None, lambda: None))
    assert discord.main() == 0 and len(c.got) == 1
    assert all(x["told"] for p in (data, kept) for x in discord.journal.load(p / "journal.json")["picks"])


def test_words():
    e = discord.embed(pick())
    f = {x["name"]: x["value"] for x in e["fields"]}
    assert e["title"] == "Ke Ren wygra" and "Jovanovic" in e["description"]
    assert f["Kurs"] == "**2.57** Superbet" and f["Graj do kursu"] == "2.09" and f["Z podatkiem"] == "+13,8%, stawka 2,7 j."
    assert "Mirjana Jovanovic wygra" == discord.embed(pick(side=2))["title"]


def test_balance_like_on_the_page():
    won = pick(status="won", profit=1.57, profit_tax=1.262)
    b = discord.balance([won, pick(**LOST, taxed=False), pick(status="void", profit=0.0, profit_tax=0.0), pick()])
    assert b["Bez podatku"]["n"] == 2 and b["Bez podatku"]["flat"] == pytest.approx(0.57) and b["Bez podatku"]["kelly"] == pytest.approx(1.71)
    assert b["Z podatkiem"]["n"] == 1 and b["Z podatkiem"]["kelly"] == pytest.approx(1.262 * 2.7)


def test_roi_above_the_table():
    assert discord.summary([])[0].endswith("brak rozliczonych typów")
    lines = discord.summary([pick(status="won", profit=1.57, profit_tax=1.262), pick(**LOST, taxed=False), pick()])
    assert lines[0] == "ROI bez podatku: +28,5% (1 j.), +28,5% (¼ Kelly), 2 typy" and lines[-1] == "Trafione 1 z 2, czekają na wynik: 1"
