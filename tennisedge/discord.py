"""Messages about new picks on a private Discord channel, and the workbook of all picks.

The workbook is published with the page after every refresh, always at the same address (see SHEET), and opens in the browser.

    python -m tennisedge.discord        after a refresh; needs the address of the channel's webhook in DISCORD_WEBHOOK

The address is a password to the channel: it lives only in the secrets of the repository and is never printed. A pick that has
been announced carries the time in `told`, in the record itself, so nothing is announced twice and what could not be sent is
sent after the next refresh.
"""
from __future__ import annotations

import argparse
import io
import json
import logging
import math
import os
import re
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
import xlsxwriter

from . import journal
from .common import DATA, LOG, NOW, WARSAW, iso, parse_time, utcnow, write_json
from .market import MIN_EV, TAX
from .odds import BOOKS

WEBHOOK = re.compile(r"https://(?:\w+\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+")
PER_MESSAGE = 10                    # embeds Discord takes in one message
TRIES = 4
STATUS = {"won": "trafiony", "lost": "nietrafiony", "void": "zwrot", "pending": "czeka"}
COLOR = 0x1D6FF2


class DiscordError(RuntimeError):
    """Never carries the address of the webhook."""


# ---------------------------------------------------------------- words
def num(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def signed(value: float, digits: int = 1) -> str:
    return ("+" if value > 0 else "−" if value < 0 else "") + num(abs(value), digits)


def pct(value: float | None, digits: int = 0) -> str:
    return "–" if value is None else num(100 * value, digits) + "%"


def plain(text: Any) -> str:
    """Names come from other sites: no formatting, links or mentions out of them."""
    return re.sub(r"([\\*_~`|>\[\]()#@<])", r"\\\1", str(text or "")).strip()


def plural(n: int, one: str, few: str, many: str) -> str:
    return one if n == 1 else few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


def local(value: Any) -> datetime | None:
    t = parse_time(value)
    return t.astimezone(WARSAW).replace(tzinfo=None) if t else None


def lowest(odds: float) -> str:
    """The lowest price still worth playing, rounded up."""
    return f"{math.ceil(odds * 100 - 1e-9) / 100:.2f}"


# ---------------------------------------------------------------- what a pick of this site looks like
TITLE, ICON, FILE = "TENNISEDGE", "🎾", "tennisedge-typy.xlsx"
PAGE = "https://cs2edge.net/tennis/#/match/"
KEPT = NOW / "record"
SITE = "https://xtydan.github.io/TydanTennisEdge/"
# Microsoft's viewer shows a public workbook in the browser, nothing is downloaded. It cannot log in, so the file stays on the old address
SHEET = "https://view.officeapps.live.com/op/view.aspx?src=" + quote(SITE + FILE, safe="")
ROI = {"Bez podatku": "ROI bez podatku", "Z podatkiem": "ROI z podatkiem"}          # results of balance() shown above the table
NOTES = ("Kurs, stawka i szansa pochodzą z chwili, gdy typ pierwszy raz się pojawił.",
         "Krecz i walkower to zwrot: nie liczą się do zysku ani skuteczności.",
         f"Kolumna z podatkiem {TAX:.0%} liczy tylko typy, które po podatku nadal miały value, po ich kursie z tej chwili.")
BOOK = lambda key: BOOKS[key].name if key in BOOKS else str(key)  # noqa: E731


def who(x: dict[str, Any]) -> tuple[str, str]:
    return x[f"name{x['side']}"], x[f"name{3 - x['side']}"]


def short(x: dict[str, Any]) -> str:
    return f"{plain(who(x)[0])} @ {x['odds']:.2f} ({BOOK(x['book'])}), {num(x['units'])} j."


def embed(x: dict[str, Any]) -> dict[str, Any]:
    name, other = who(x)
    at = parse_time(x.get("starts"))
    after = f"{signed(100 * x['ev_tax'])}%, " + (f"stawka {num(x['units_tax'])} j." if x["taxed"] else "bez value")
    fields = [("Kurs", f"**{x['odds']:.2f}** {BOOK(x['book'])}"), ("Stawka", f"{num(x['units'])} j."), ("Graj do kursu", lowest((1 + MIN_EV) / x["fair"])),
              ("Uczciwa szansa", pct(x["fair"])), ("Model / rynek", f"{pct(x['model'])} / {pct(x['market'])}"), ("Zysk bez podatku", f"{signed(100 * x['ev'])}%"), ("Z podatkiem", after)]
    return dict(title=f"{plain(name)} wygra"[:256], url=f"{PAGE}{x['mid']}", color=COLOR, description=f"z: {plain(other)}\n{plain(x['event'])}" + (f", <t:{int(at.timestamp())}:f>" if at else ""),
                fields=[dict(name=k, value=v, inline=True) for k, v in fields])


def _gain(x: dict[str, Any], key: str, stake: str | None = None) -> float | None:
    if x["status"] == "pending" or key == "profit_tax" and not x["taxed"]:
        return None
    return round(x[key] * (x[stake] if stake else 1), 3)


COLUMNS: list[tuple[str, int, str, Callable[[dict[str, Any]], Any]]] = [
    ("Dodano", 17, "time", lambda x: local(x["at"])),
    ("Typ", 26, "text", lambda x: who(x)[0]),
    ("Rywal", 26, "text", lambda x: who(x)[1]),
    ("Turniej", 18, "text", lambda x: x["event"]),
    ("Start meczu", 17, "time", lambda x: local(x.get("starts"))),
    ("Bukmacher", 12, "text", lambda x: BOOK(x["book"])),
    ("Kurs", 8, "odds", lambda x: x["odds"]),
    ("Uczciwa szansa", 10, "pct", lambda x: x["fair"]),
    ("Oczekiwany zysk", 12, "spct", lambda x: x["ev"]),
    ("Stawka (j.)", 9, "stake", lambda x: x["units"]),
    ("Status", 12, "text", lambda x: STATUS[x["status"]]),
    ("Wynik meczu", 16, "text", lambda x: (x["score"] + (" krecz" if x.get("ret") else "")) if x.get("score") else None),
    ("Zysk przy 1 j.", 13, "gain", lambda x: _gain(x, "profit")),
    ("Zysk Kelly", 10, "gain", lambda x: _gain(x, "profit", "units")),
    ("Kurs wobec ostatniego", 13, "spct", lambda x: x.get("closing")),
    ("Kurs (z podatkiem)", 12, "odds", lambda x: (x.get("odds_tax") or x["odds"]) if x["taxed"] else None),
    ("Stawka z podatkiem (j.)", 12, "stake", lambda x: x["units_tax"] if x["taxed"] else None),
    ("Zysk Kelly po podatku", 13, "gain", lambda x: _gain(x, "profit_tax", "units_tax")),
]


def balance(picks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    done = [x for x in picks if x["status"] in ("won", "lost")]
    return {"Bez podatku": tally([(x["profit"], x["units"]) for x in done]), "Z podatkiem": tally([(x["profit_tax"], x["units_tax"]) for x in done if x["taxed"]])}


# ---------------------------------------------------------------- the workbook
def tally(bets: list[tuple[float, float]]) -> dict[str, Any]:
    """bets: (profit of one unit, stake) of the graded picks."""
    n, flat, staked = len(bets), sum(g for g, _ in bets), sum(s for _, s in bets)
    kelly = sum(g * s for g, s in bets)
    return dict(n=n, won=sum(g > 0 for g, _ in bets), flat=flat, staked=staked, kelly=kelly, roi=flat / n if n else None, kroi=kelly / staked if staked else None)


def roi_line(name: str, t: dict[str, Any]) -> str:
    if not t["n"]:
        return f"{name}: brak rozliczonych typów"
    return f"{name}: {signed(100 * t['roi'])}% (1 j.), {signed(100 * t['kroi'])}% (Kelly), {t['n']} {plural(t['n'], 'typ', 'typy', 'typów')}"


def summary(picks: list[dict[str, Any]]) -> list[str]:
    """The lines above the table: visible as soon as the file is opened."""
    results = balance(picks)
    t, waiting = next(iter(results.values())), sum(x["status"] == "pending" for x in picks)
    return [roi_line(name, results[key]) for key, name in ROI.items()] + [f"Trafione {t['won']} z {t['n']}, czekają na wynik: {waiting}"]


def workbook(picks: list[dict[str, Any]], now: datetime) -> bytes:
    """All picks, the newest first, and the balance. Plain values, so every phone shows them."""
    out = io.BytesIO()
    wb = xlsxwriter.Workbook(out, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False, "strings_to_numbers": False})
    base = dict(font_name="Calibri", font_size=11, valign="vcenter")
    head = wb.add_format(base | dict(bold=True, font_color="white", bg_color="#1D3557", align="center", text_wrap=True, border=1, border_color="#1D3557"))
    form = {"text": wb.add_format(base | dict(indent=1)), "none": wb.add_format(base | dict(align="right")), "time": wb.add_format(base | dict(num_format="dd.mm.yyyy hh:mm", align="left")), "odds": wb.add_format(base | dict(num_format="0.00")),
            "pct": wb.add_format(base | dict(num_format="0%")), "spct": wb.add_format(base | dict(num_format="+0.0%;-0.0%;0.0%")), "stake": wb.add_format(base | dict(num_format="0.0")),
            "gain": wb.add_format(base | dict(num_format="+0.00;-0.00;0.00")), "int": wb.add_format(base | dict(num_format="0"))}
    good, bad = wb.add_format(dict(font_color="#0B6B3A", bg_color="#DDF3E6")), wb.add_format(dict(font_color="#A4262C", bg_color="#FBE3E4"))
    title, small = wb.add_format(base | dict(bold=True, font_size=16)), wb.add_format(base | dict(font_color="#5B6B7F"))
    ws, total = wb.add_worksheet("Typy"), wb.add_worksheet("ROI i bilans")
    rows = sorted(picks, key=lambda x: (x["at"], x.get("starts") or ""), reverse=True)
    lines = summary(picks)
    ws.set_row(0, 19 * len(lines) + 4)
    ws.merge_range(0, 0, 0, 2, "\n".join(lines), wb.add_format(base | dict(bold=True, font_size=12, text_wrap=True, bg_color="#EAF1FB")))
    ws.set_row(1, 32)
    for c, (name, width, kind, value) in enumerate(COLUMNS):
        ws.set_column(c, c, width)
        ws.write_string(1, c, name, head)
        for r, x in enumerate(rows, 2):
            v = value(x)
            if v is None:
                ws.write_blank(r, c, None, form[kind])
            elif kind == "time":
                ws.write_datetime(r, c, v, form[kind])
            elif kind == "text":
                ws.write_string(r, c, str(v), form[kind])
            else:
                ws.write_number(r, c, v, form[kind])
    if rows:
        ws.autofilter(1, 0, len(rows) + 1, len(COLUMNS) - 1)
        for c, (name, _, kind, _) in enumerate(COLUMNS):
            if kind == "gain":
                ws.conditional_format(2, c, len(rows) + 1, c, dict(type="cell", criteria=">", value=0, format=good))
                ws.conditional_format(2, c, len(rows) + 1, c, dict(type="cell", criteria="<", value=0, format=bad))
            if name == "Status":
                ws.conditional_format(2, c, len(rows) + 1, c, dict(type="cell", criteria="==", value='"trafiony"', format=good))
                ws.conditional_format(2, c, len(rows) + 1, c, dict(type="cell", criteria="==", value='"nietrafiony"', format=bad))
    ws.freeze_panes(2, 0)                                      # on a phone frozen columns would fill the screen
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(1)
    total.set_column(0, 0, 32)
    total.set_column(1, 4, 16)
    total.write_string(0, 0, f"{TITLE}: ROI i bilans typów", title)
    total.write_string(1, 0, f"Stan z {local(iso(now)):%d.%m.%Y, %H:%M}. Jednostka to 1% budżetu.", small)
    results = balance(picks)
    for c, name in enumerate(["", *results]):
        total.write_string(3, c, name, head)
    waiting = sum(x["status"] == "pending" for x in picks)
    lines = [("Rozliczone typy", "int", "n"), ("Trafione", "int", "won"), ("Skuteczność", "pct", None), ("Zysk, stawka 1 j. (j.)", "gain", "flat"), ("ROI, stawka 1 j.", "spct", "roi"),
             ("Postawione, Kelly (j.)", "stake", "staked"), ("Zysk, Kelly (j.)", "gain", "kelly"), ("ROI, Kelly", "spct", "kroi")]
    for r, (name, kind, key) in enumerate(lines, 4):
        total.write_string(r, 0, name, form["text"])
        for c, t in enumerate(results.values(), 1):
            v = (t["won"] / t["n"] if t["n"] else None) if key is None else t[key]
            total.write_string(r, c, "–", form["none"]) if v is None else total.write_number(r, c, v, form[kind])
    total.write_string(13, 0, "Czekają na wynik", form["text"])
    total.write_number(13, 1, waiting, form["int"])
    for r, note in enumerate(NOTES, 15):
        total.write_string(r, 0, note, small)
    wb.close()
    return out.getvalue()


# ---------------------------------------------------------------- sending
LINK = f"📊 [Excel: wszystkie typy i bilans](<{SHEET}>)"


def send(url: str, content: str, embeds: list[dict[str, Any]], post: Callable[..., Any] = requests.post, sleep: Callable[[float], None] = time.sleep) -> None:
    body = dict(username=TITLE, content=content[:2000], embeds=embeds, allowed_mentions=dict(parse=[]))
    why = ""
    for attempt in range(TRIES):
        files = {"payload_json": (None, json.dumps(body, ensure_ascii=False), "application/json")}
        try:
            r = post(url, params={"wait": "true"}, files=files, timeout=30)
        except requests.RequestException as exc:
            why = type(exc).__name__                            # the text of the error would show the address
            sleep(2 * (attempt + 1))
            continue
        if r.status_code < 300:
            return
        why = f"answer {r.status_code}"
        if r.status_code == 429:
            try:
                wait = float(r.json().get("retry_after", 5))
            except (ValueError, TypeError, AttributeError):
                wait = 5.0
            sleep(min(60.0, wait + 0.5))
        elif r.status_code >= 500:
            sleep(2 * (attempt + 1))
        else:
            break                                               # 401 and 404: the webhook was removed or copied wrongly
    raise DiscordError(f"Discord did not take the message ({why})")


def announce(j: dict[str, Any], url: str, now: datetime, post: Callable[..., Any] = requests.post, sleep: Callable[[float], None] = time.sleep, saved: Callable[[], None] = lambda: None) -> int:
    """Send what has not been sent yet and mark it. saved() is called after every message that arrived."""
    fresh = [x for x in j["picks"] if not x.get("told")]
    if not fresh:
        return 0
    first = len(fresh) == len(j["picks"]) and any(x["at"] < j["at"] for x in fresh)
    # picks made before the channel was connected, and matches that began before the message could be sent, are not announced
    news = [x for x in fresh if x["status"] == "pending" and (not x.get("starts") or parse_time(x["starts"]) > now) and not (first and x["at"] < j["at"])]
    if first:
        send(url, f"{ICON} **{TITLE}**: powiadomienia działają. Każdy nowy typ pojawi się tutaj.\n{LINK}", [], post, sleep)
    for x in fresh:
        if x not in news:
            x["told"] = iso(now)
    saved()
    news.sort(key=lambda x: x.get("starts") or "")
    parts = [news[i:i + PER_MESSAGE] for i in range(0, len(news), PER_MESSAGE)]
    for i, part in enumerate(parts):
        n = len(part)
        text = f"{ICON} {'Nowy typ' if n == 1 else f'{n} ' + plural(n, 'nowy typ', 'nowe typy', 'nowych typów')}: " + "; ".join(short(x) for x in part) + (f"\n{LINK}" if i == len(parts) - 1 else "")
        send(url, text, [embed(x) for x in part], post, sleep)
        for x in part:
            x["told"] = iso(now)
        saved()
    return len(news)


def main() -> int:
    p = argparse.ArgumentParser(description="Tell the Discord channel about new picks.")
    p.add_argument("--data", type=Path, default=DATA, help="folder of the record")
    p.add_argument("--kept", type=Path, default=KEPT, help="copy of the record for the next refresh")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    url = os.getenv("DISCORD_WEBHOOK", "").strip()
    if not url:
        LOG.info("No DISCORD_WEBHOOK: nothing is sent")
        return 0
    if not WEBHOOK.fullmatch(url):
        LOG.error("DISCORD_WEBHOOK is not the address of a Discord webhook")
        return 1
    path = args.data / "journal.json"
    j = journal.load(path)

    def saved() -> None:
        write_json(path, j)
        journal.copy(args.data, args.kept)
    try:
        LOG.info("%s new picks announced", announce(j, url, utcnow(), saved=saved))
    except DiscordError as exc:
        LOG.error("%s; the next refresh tries again", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
