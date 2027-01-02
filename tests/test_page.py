"""The page is in English, and every explanation that it asks for exists."""
import re
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
PAGE = (WEB / "app.js").read_text(encoding="utf-8")


def test_no_polish_left():
    text = PAGE.replace("/ł/g", "").replace("-typy.xlsx", "") + (WEB / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ„]", text)
    assert not re.search(r"\b(mecz\w*|kurs\w*|zawodni\w*|szans\w*|stawk\w*|rynek|zysk|wynik\w*|typy|brak|jest)\b", re.sub(r"const OLD = .*", "", text))


def test_every_explanation_exists():
    """A key that is missing in TIPS would be shown as it is, for example 'pickOdds'."""
    block = PAGE[PAGE.index("const TIPS = {"):PAGE.index("const tipOf =")]
    known = set(re.findall(r"(?:^|[{,]|\n)\s*'?([A-Za-z_][\w ()]*?)'?: ['\"]", block))
    asked = set(re.findall(r"tipOf\('(\w+)'\)", PAGE)) | set(re.findall(r"\b(?:th|word)\((?:'[^']*'|`[^`]*`), '(\w+)'", PAGE)) | set(re.findall(r"\bstat\((?:[^`]|`[^`]*`)*?, '(\w+)'\)", PAGE)) | set(re.findall(r"'(s[A-Z]\w+|t[A-Z]\w+)'", PAGE))
    assert len(asked) > 50 and not asked - known, asked - known


def test_reasons_match_the_server():
    """The page names the parts of a forecast by their order."""
    from tennisedge import build
    names = re.findall(r"^    \['([^']+)', '", PAGE[PAGE.index("const WHY = ["):PAGE.index("const tipOf =")], re.M)
    assert names == [*build.REASONS, "Match conditions"]


def test_the_old_report_has_the_keys_of_the_page():
    import json
    bets = json.loads((WEB.parent / "models" / "report.json").read_text(encoding="utf-8"))["bets"]
    assert {b["taxed"] for b in bets} == {True, False} and all(sum(b["year"] == "all" and b["taxed"] == t for b in bets) == 1 for t in (True, False))
