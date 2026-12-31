"""The forecast: ratings and form of both players in, chance to win out.

A gradient boosted model weighs the ratings against each other (a long memory suits a regular, a short one a newcomer) and
corrects them for experience, rest and level. It sees every match from both sides; the forecast is the average of the two
views, so it does not matter who is listed first.
"""
from __future__ import annotations

import gzip
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from .common import read_json
from .form import FIELDS, STORY, story, walk
from .ratings import NETS, network

GAPS = [n.name for n in NETS] + ["elo", "elos", "fast", "slow", "mfast", "mslow", "lv"]              # only the difference matters
OWN = [n.name + "i" for n in NETS if n.name not in ("n60", "n500")] + ["elo", "n", "n30", "n90", "n365", "rest", "g2", "g7", "hurt", "ns", "lv", *STORY, "seed", "entry", "home"]
MATCH = ["level", "q", "ro", "surf", "women"]


def signals(m: pd.DataFrame, prior: dict[int, float], first: int, workers: int = 2, nation: dict[int, str] | None = None) -> pd.DataFrame:
    """Everything the model reads, for each match from day `first` on (earlier rows are empty in the rating columns)."""
    net, form = network(m, prior, first, workers=workers), walk(m)
    more = story(m, (net.n250_1 - net.n250_2).to_numpy(float), (form.elo_1 - form.elo_2).to_numpy(float), nation or {})
    return pd.concat([net, form, more], axis=1)


def view(s: pd.DataFrame, m: pd.DataFrame, turned: bool = False) -> pd.DataFrame:
    """The inputs of the model as seen by p1, or by p2 when turned."""
    one, two = ("_2", "_1") if turned else ("_1", "_2")
    x = {"d_" + c: s[c + one].to_numpy("float32") - s[c + two].to_numpy("float32") for c in GAPS}
    for c in OWN:
        x[c + "1"], x[c + "2"] = s[c + one].to_numpy("float32"), s[c + two].to_numpy("float32")
    for c in MATCH:
        x[c] = m[c].to_numpy("float32")
    x["level"] = np.log(np.maximum(x["level"], 10))
    return pd.DataFrame(x)


def both_views(model: Any, s: pd.DataFrame, m: pd.DataFrame) -> np.ndarray:
    """Log-odds of p1."""
    return (model.predict(view(s, m), raw_score=True) - model.predict(view(s, m, turned=True), raw_score=True)) / 2


def save_booster(model: lgb.Booster, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(model.model_to_string().encode(), 9, mtime=0))


class Models:
    """The learned files of models/."""

    def __init__(self, folder: Path) -> None:
        self.params: dict[str, Any] = read_json(folder / "params.json")
        self.win = lgb.Booster(model_str=gzip.decompress((folder / "win.txt.gz").read_bytes()).decode())


__all__ = ["FIELDS", "STORY", "Models", "both_views", "save_booster", "signals", "view"]
