"""Genshin Impact's official news on HoYoLAB: who HoYoverse has revealed.

Weeks before a character is on a banner, HoYoverse's official HoYoLAB account posts their
reveal, with the facts in a fixed shape ("◆Name: …", "◆Title: …", "◆ Vision: Cryo"). We read
the public, read-only news feed and keep only those facts plus a link to the post, never the
posts' text or pictures. Rarity, weapon and kit aren't in a reveal; they come later.
"""

from __future__ import annotations

import html
import re
from typing import Any

import httpx

from app.sources.common import SourceError

API = "https://bbs-api-os.hoyolab.com/community/post/wapi"
HEADERS = {"x-rpc-language": "en-us"}
GENSHIN = 2  # HoYoLAB's game id
INFO = 3  # news list type: 1 notices, 2 events, 3 info (reveals are posted here)
POST_URL = "https://www.hoyolab.com/article/{post_id}"
ELEMENTS = ("Pyro", "Hydro", "Anemo", "Electro", "Dendro", "Cryo", "Geo")

_NAME = re.compile(r"[A-Za-z][A-Za-z .'-]{1,39}")
_BREAK = re.compile(r"</p>|<br\s*/?>|</div>|</h\d>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_FIELD = re.compile(r"^◆\s*([^:]{1,40}?)\s*:\s*(.{1,80})$")
# News that's clearly not a character reveal (saves opening the post).
_NOT_A_REVEAL = re.compile(
    r"\b(version|event|events|notice|trailer|update|maintenance|wonderland|tcg|overview|"
    r"season|contest|wish|wishes|issues|teaser|preview|program|showcase|collected)\b|"
    r"〓",
    re.IGNORECASE,
)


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


async def fetch_post(http: httpx.AsyncClient, post_id: str) -> str:
    """One post's HTML."""
    data = await _get(http, "getPostFull", post_id=post_id)
    return str(((data.get("post") or {}).get("post") or {}).get("content") or "")


def might_be_reveal(subject: str) -> bool:
    return not _NOT_A_REVEAL.search(subject)


def lines(content: str) -> list[str]:
    """A post's HTML as plain lines, one per paragraph."""
    out = []
    for chunk in _BREAK.split(content):
        text = " ".join(html.unescape(_TAG.sub(" ", chunk)).split())
        if text:
            out.append(text)
    return out


def parse_reveal(content: str) -> dict[str, str] | None:
    """{name, title, element} from a reveal post, or None if the post isn't one."""
    fields: dict[str, str] = {}
    element = None
    for line in lines(content):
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
