"""Genshin Impact's official news on HoYoLAB: who's coming, and which banners are open.

Three kinds of post on HoYoverse's official HoYoLAB account, each in a fixed shape:

- a character's **reveal**, weeks before their banner ("◆Name: …", "◆ Vision: Cryo");
- their **skill showcase**, about ten days before, which says when their banner opens;
- the **Event Wishes Notice**, 2 to 5 days before each phase, with every banner's
  characters, weapons and dates. (Our game data only has a phase's banners up to 5 days
  *after* it opens.)

We read the public, read-only news feed and keep only those facts plus a link to the post,
never the posts' text or pictures.
"""

from __future__ import annotations

import html
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import httpx

from app.sources.common import SourceError

API = "https://bbs-api-os.hoyolab.com/community/post/wapi"
HEADERS = {"x-rpc-language": "en-us"}
GENSHIN = 2  # HoYoLAB's game id
INFO = 3  # news list type: 1 notices, 2 events, 3 info (all three kinds are posted here)
POST_URL = "https://www.hoyolab.com/article/{post_id}"
ELEMENTS = ("Pyro", "Hydro", "Anemo", "Electro", "Dendro", "Cryo", "Geo")

Topic = Literal["reveal", "showcase", "wishes"]

_NAME = re.compile(r"[A-Za-z][A-Za-z .'-]{1,39}")
_BREAK = re.compile(r"</p>|<br\s*/?>|</div>|</h\d>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_FIELD = re.compile(r"^◆\s*([^:]{1,40}?)\s*:\s*(.{1,80})$")
# News that's clearly not about a new character (saves opening the post).
_NOT_A_REVEAL = re.compile(
    r"\b(version|event|events|notice|trailer|update|maintenance|wonderland|tcg|overview|"
    r"season|contest|wish|wishes|issues|teaser|preview|program|showcase|wallpaper|merch|"
    r"cutscene|emojis|offline)\b|〓",
    re.IGNORECASE,
)

# "Title" Name (Element), as every official post writes a character.
_CHARACTER = re.compile(rf'"[^"]*"\s+([^"()]+?)\s+\((?:{"|".join(ELEMENTS)})\)')
_WEAPON_TYPE = re.compile(r"\s*\((?:Sword|Claymore|Polearm|Bow|Catalyst)\)")
_SECTION = re.compile(r'^Event Wish "(.+?)"\s*[-–—]\s*(.+)$')
_STAMP = r"(\d{4})/(\d{1,2})/(\d{1,2})\s+(\d{1,2}):(\d{2})"
_DURATION = re.compile(
    rf"^(?:After the Version .+? update|{_STAMP})\s*[-–—~]\s*{_STAMP}$", re.IGNORECASE
)
_MONTHS = [
    *("january", "february", "march", "april", "may", "june"),
    *("july", "august", "september", "october", "november", "december"),
]
_DAY = re.compile(rf"\b({'|'.join(_MONTHS)})\s+(\d{{1,2}})\b", re.IGNORECASE)


async def _get(http: httpx.AsyncClient, path: str, **params: Any) -> dict[str, Any]:
    try:
        resp = await http.get(f"{API}/{path}", params=params, headers=HEADERS, timeout=30.0)
        body = resp.json()
    except (httpx.HTTPError, ValueError):
        raise SourceError("network", "Couldn't reach HoYoLAB's news right now.") from None
    if resp.status_code != 200 or not isinstance(body, dict) or body.get("retcode") != 0:
        code = body.get("retcode") if isinstance(body, dict) else resp.status_code
        raise SourceError("news_error", f"HoYoLAB's news returned an error ({code}).")
    return body.get("data") or {}


async def fetch_list(http: httpx.AsyncClient, pages: int = 3) -> list[dict[str, Any]]:
    """The newest official info posts: id, subject and when it was posted (Unix seconds)."""
    out: list[dict[str, Any]] = []
    last_id = ""
    for _ in range(pages):
        data = await _get(
            http, "getNewsList", gids=GENSHIN, type=INFO, page_size=25, last_id=last_id
        )
        for item in data.get("list") or []:
            post = item.get("post") or {}
            if post.get("post_id"):
                out.append(
                    {
                        "post_id": str(post["post_id"]),
                        "subject": str(post.get("subject") or ""),
                        "created_at": int(post.get("created_at") or 0),
                    }
                )
        last_id = str(data.get("last_id") or "")
        if data.get("is_last") or not last_id:
            break
    return out


async def fetch_post(http: httpx.AsyncClient, post_id: str) -> list[str]:
    """One post's text, a line per paragraph."""
    data = await _get(http, "getPostFull", post_id=post_id)
    return post_lines((data.get("post") or {}).get("post") or {})


def _plain(text: str) -> str:
    """One space between words, straight quotes."""
    text = text.translate(str.maketrans({"“": '"', "”": '"', "’": "'", "‘": "'"}))
    return " ".join(text.split())


def lines(content: str) -> list[str]:
    """A post's HTML as plain lines, one per paragraph."""
    found = (_plain(html.unescape(_TAG.sub(" ", chunk))) for chunk in _BREAK.split(content))
    return [line for line in found if line]


def post_lines(post: dict[str, Any]) -> list[str]:
    """A post's text. Newer posts keep it in `structured_content` (a list of inserts) and may
    leave only a language code in `content`; others have HTML."""
    try:
        ops = json.loads(post.get("structured_content") or "[]")
    except ValueError:
        ops = []
    inserts = [op.get("insert") for op in ops if isinstance(op, dict)]
    text = "".join(i if isinstance(i, str) else "\n" for i in inserts)
    found = [line for line in map(_plain, text.splitlines()) if line]
    return found or lines(str(post.get("content") or ""))


def topic(subject: str) -> Topic | None:
    """What a post is about, from its title; None: nothing for us, don't open it."""
    low = subject.casefold()
    if "event wishes notice" in low:
        return "wishes"
    if "skill showcase" in low:
        return "showcase"
    return None if _NOT_A_REVEAL.search(subject) else "reveal"


def parse_reveal(text: list[str]) -> dict[str, str] | None:
    """{name, title, element} from a reveal post, or None if the post isn't one."""
    fields: dict[str, str] = {}
    element = None
    for line in text:
        m = _FIELD.match(line)
        if not m:
            continue
        label, value = m.group(1).strip().casefold(), m.group(2).strip()
        if label in ("name", "title") and label not in fields:
            fields[label] = value
        elif value in ELEMENTS and element is None:  # "Vision", "Gnosis", "Stellar Linchpin"…
            element = value
    name = fields.get("name", "")
    if not element or not _NAME.fullmatch(name):
        return None
    return {"name": name, "title": fields.get("title", "")[:80], "element": element}


def parse_showcase(subject: str, text: list[str], posted: datetime) -> dict[str, Any] | None:
    """Who a skill showcase is about and when they arrive: {name, title, element, rarity,
    banner, opens (date), phase}. Phase 1 opens with a version update, phase 2 mid-version."""
    subject = _plain(subject)
    who = re.search(r'"([^"]+)"\s+([A-Za-z][A-Za-z .\'-]*)$', subject)
    if not who or not _NAME.fullmatch(who[2].strip()):
        return None
    name = who[2].strip()
    says = next((line for line in text if _DAY.search(line)), "")
    day = _DAY.search(says)
    if not day:
        return None
    opens = _dated(day[1], int(day[2]), posted)
    if opens is None:
        return None
    element = re.search(rf"{re.escape(name)} \(({'|'.join(ELEMENTS)})\)", says)
    banner = re.search(r'"([^"]+)"\s+Event Wish|Event Wish\s+"([^"]+)"', says)
    # A new 4★ is shown in a "Character Introduction and Skill Showcase".
    four = subject.casefold().startswith("character introduction")
    return {
        "name": name,
        "title": who[1][:80],
        "element": element[1] if element else None,
        "rarity": 4 if four else 5 if banner else None,
        "banner": (banner[1] or banner[2]) if banner else None,
        "opens": opens.date().isoformat(),
        "phase": 1 if "update" in says.casefold() else 2,
    }


def _dated(month: str, day: int, posted: datetime) -> datetime | None:
    """A "December 16" in a post: the first one from about when it was posted."""
    try:
        when = datetime(posted.year, _MONTHS.index(month.casefold()) + 1, day, tzinfo=UTC)
        if when < posted - timedelta(days=30):  # posted in December about January
            when = when.replace(year=posted.year + 1)
    except ValueError:  # February 30
        return None
    return when


def notice_of(subject: str) -> tuple[str | None, int | None]:
    """(version, phase) from a notice's title; the version is None if it isn't a number."""
    version = re.search(r"Version\s+(\d+\.\d+)", subject)
    phase = re.search(r"Phase\s+(I{1,2}|[12])\s*$", subject)
    return (
        version[1] if version else None,
        None if not phase else 2 if phase[1] in ("II", "2") else 1,
    )


def parse_wishes(text: list[str]) -> list[dict[str, Any]]:
    """The character and weapon banners in an Event Wishes Notice: {gacha_type, name, start,
    end, featured5, featured4}. Times are server-local; `start` is None when a banner opens
    with the version update. (Chronicled and other wishes are left out.)"""
    out = []
    section: list[str] = []
    for line in [*map(_plain, text), 'Event Wish "" - end']:
        if line.startswith('Event Wish "'):
            row = _wish(section)
            if row and all(r["gacha_type"] != row["gacha_type"] for r in out):
                out.append(row)
            section = [line]
        elif section:
            section.append(line)
    return out


def _wish(section: list[str]) -> dict[str, Any] | None:
    """One banner. Only the first line of each kind counts: the notice's later wishes don't
    always start with a title line of their own."""
    title = _SECTION.match(section[0]) if section else None
    if not title:
        return None
    name, boosted = title[1], title[2]
    when = next((m for m in map(_DURATION.match, section) if m), None)
    if when is None:
        return None
    fours = next((x for x in section if "4-star" in x and re.match(r"●\s*During", x)), "")
    if _WEAPON_TYPE.search(boosted):
        kind = "302"
        five, four = _weapons(boosted), _weapons(fours)
    else:
        pool = next((m[1] for m in (re.search(r'This is for "([^"]+?)\.?"', x) for x in section)
                     if m), "")  # fmt: skip
        kind = {"Character Event Wish": "301", "Character Event Wish-2": "400"}.get(pool)
        five, four = _CHARACTER.findall(boosted), _CHARACTER.findall(fours)
    if kind is None or not five:
        return None
    start = _stamp(when.groups()[:5])
    end = _stamp(when.groups()[5:])
    if end is None or (start and start >= end):
        return None
    return {
        "gacha_type": kind,
        "name": name,
        "start": start.isoformat(sep=" ") if start else None,
        "end": end.isoformat(sep=" "),
        "featured5": list(dict.fromkeys(five)),
        "featured4": list(dict.fromkeys(four)),
    }


# What can stand between two weapons in a list, after "(Sword)".
_JOINER = re.compile(
    r"^,?\s*(?:and\s+|as well as\s+)?(?:the\s+(?=event-exclusive|4-star))?"
    r"(?:event-exclusive\s+)?(?:4-star weapons?\s+)?",
    re.IGNORECASE,
)


def _weapons(text: str) -> list[str]:
    """Names in "…weapons A (Sword), B and C (Bow), as well as the 4-star weapons D (Bow)…"."""
    first, *rest = _WEAPON_TYPE.split(text)[:-1] or [""]
    first = re.split(r"\bweapons?\s|\brates? for\s", first, flags=re.IGNORECASE)[-1]
    names = [first, *(_JOINER.sub("", part) for part in rest)]
    return [name for name in (n.strip(' "') for n in names) if name]


def _stamp(parts: tuple[str | None, ...]) -> datetime | None:
    if not all(parts):
        return None
    try:
        return datetime(*(int(p) for p in parts))  # type: ignore[arg-type]
    except ValueError:
        return None
