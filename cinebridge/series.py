"""Conservative single-episode matching for opt-in 115 subscriptions."""

import re
import unicodedata
from collections import defaultdict

from .connectors import _FULL_PACK_RE, _parse_cn_or_int, choose_candidate, normalize

_CN = r"(?:[0-9]{1,4}|[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])"
_SEASON = re.compile(
    rf"(?<![a-z0-9])s(?:eason)?[ ._-]*(\d{{1,3}})(?=ep?\d|[^a-z0-9]|$)|第\s*({_CN})\s*季", re.I
)
_EPISODE = re.compile(rf"(?<![a-z0-9])ep?[ ._-]*(\d{{1,4}})(?![a-z0-9])|第\s*({_CN})\s*[集话]", re.I)
_SKIP = re.compile(
    r"更(?:新)?[至到]|连更|预告|花絮|特辑|番外|解说|抢先看|删减片段|精华|彩蛋|剧透|"
    r"(?<![a-z])(?:trailer|teaser|preview|sample|extras?|specials?)(?![a-z])|"
    r"(?:\d|[集话])\s*[-~～至到+&、,–—]\s*(?:第|S\d+E|EP?)?\d{1,4}(?![0-9pki])",
    re.I,
)


def _numbers(pattern, text):
    return {_parse_cn_or_int(m[1] or m[2]) for m in pattern.finditer(text)}


def series_identity(title):
    title = unicodedata.normalize("NFKC", title).strip()
    seasons = _numbers(_SEASON, title)
    season = next(iter(seasons), 1)
    base = _SEASON.sub(" ", title).strip(" ._-()")
    if (not normalize(base) or len(seasons) > 1 or not season or season > 99
            or re.search(r"第.{1,5}季|全.{1,4}季", base)):
        raise ValueError("无法确认季号")
    return base, season


def episode_candidates(sub, items):
    """Group by episode before applying Cue's title, year and quality ranking."""
    groups = defaultdict(list)
    for item in items:
        fields = {key: unicodedata.normalize("NFKC", str(item.get(key) or "")) for key in ("name", "title")}
        text = " / ".join(fields.values())
        if _FULL_PACK_RE.search(text) or _SKIP.search(text):
            continue
        seasons = _numbers(_SEASON, text) or {1}
        if seasons != {sub["season"]}:
            continue
        stripped = {key: _SEASON.sub(" ", val) for key, val in fields.items()}
        numbers = _numbers(_EPISODE, " / ".join(stripped.values()))
        if len(numbers) != 1:
            continue
        episode = numbers.pop()
        if not episode or not sub["start_episode"] <= episode <= (sub["end_episode"] or 9999):
            continue
        clean = {key: _EPISODE.sub(" ", val) for key, val in stripped.items()}
        groups[episode].append({**item, **clean})

    result = {}
    for ep in sorted(groups):
        best = choose_candidate(sub["title"], sub["year"], groups[ep])
        if best:
            result[ep] = best["id"]
    return result
