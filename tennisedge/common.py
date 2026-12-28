"""Names, times and small file helpers shared by all modules."""
from __future__ import annotations

import json
import logging
import math
import os
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CACHE = Path(os.getenv("TENNISEDGE_CACHE", ROOT / "cache"))
PAST, NOW = CACHE / "past", CACHE / "now"        # finished seasons never change; what belongs to the current one does
MODELS = ROOT / "models"
DATA = ROOT / "data"
WARSAW = ZoneInfo("Europe/Warsaw")
DAY0 = date(2017, 1, 1)                 # day numbers used by the model count from here
FIRST_SEASON = 2017
USER_AGENT = "TennisEdge/1.0 (private research; github.com/xTydan/TydanTennisEdge)"

LOG = logging.getLogger("tennisedge")


# ---------------------------------------------------------------- names
def words(name: Any) -> list[str]:
    """'Jiangxue HAN' -> ['jiangxue', 'han']; accents, dots and hyphens do not matter."""
    text = unicodedata.normalize("NFKD", str(name or "").replace("ł", "l").replace("Ł", "L").replace("ø", "o").replace("đ", "d").replace("Đ", "D"))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z ]", " ", text.replace("'", "").replace("’", "")).split()


def name_key(name: Any) -> str:
    return " ".join(words(name))


def pretty(name: Any) -> str:
    """The name as people write it: 'Jiangxue HAN' -> 'Jiangxue Han', 'lamiss Houas' -> 'Lamiss Houas'."""
    text = str(name or "")
    least = 1 if text.isupper() else 3                      # 'AJ Smith' keeps its initials, 'REDA EL AOUNI' does not
    parts = ["-".join(x.capitalize() for x in w.split("-") if x) if len(w) >= least and w.isupper() else w for w in text.split()]
    if parts and parts[0][:1].islower():
        parts[0] = parts[0][:1].upper() + parts[0][1:]
    return " ".join(parts)


def same_person(a: Any, b: Any) -> bool:
    """Do two spellings mean the same player? Used only between the two players of one match, so it may be generous:
    'Balan, Sara Victoria', 'S. V. Balan' and 'Sara Balan' are all 'Sara Victoria Balan'."""
    x, y = words(str(a).replace(",", " ")), words(str(b).replace(",", " "))
    if not x or not y:
        return False
    if set(x) == set(y) or "".join(sorted(x)) == "".join(sorted(y)):
        return True
    long = {w for w in x if len(w) > 2} & {w for w in y if len(w) > 2}
    if not long:
        return "".join(x) == "".join(y)
    rest_x, rest_y = [w for w in x if w not in long], [w for w in y if w not in long]
    if len(long) >= 2 or not rest_x or not rest_y:
        return True
    # one common word (usually the surname): the other names must at least look alike
    return any(p[0] == q[0] and (len(p) <= 2 or len(q) <= 2 or p[:3] == q[:3] or SequenceMatcher(None, p, q).ratio() >= 0.8) for p in rest_x for q in rest_y)


# ---------------------------------------------------------------- time
def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip().replace(" ", "T", 1)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def warsaw_date(value: Any) -> str:
    """Calendar day in Poland; the page and the daily budget follow it."""
    return parse_time(value).astimezone(WARSAW).strftime("%Y-%m-%d")


def day_number(value: Any) -> int:
    d = date.fromisoformat(value[:10]) if isinstance(value, str) else value.date() if isinstance(value, datetime) else value
    return (d - DAY0).days


def day_date(n: int) -> str:
    return (DAY0 + timedelta(days=int(n))).isoformat()


# ---------------------------------------------------------------- numbers
def logit(p: float) -> float:
    p = min(0.998, max(0.002, p))
    return math.log(p / (1 - p))


def expit(z: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def clean(value: Any, digits: int = 4) -> Any:
    """Plain rounded numbers for JSON; not-a-number becomes None."""
    if value is None:
        return None
    number = float(value)
    return round(number, digits) if math.isfinite(number) else None


# ---------------------------------------------------------------- files
def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as exc:
        LOG.warning("Ignoring unreadable %s: %s", path, exc)
        return default


def write_json(path: Path, data: Any, indent: int | None = None) -> None:
    """Write through a temporary file, so a stopped run never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":"), allow_nan=False) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)
