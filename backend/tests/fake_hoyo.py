"""A fake getGachaLog server for tests: pages newest → oldest, 20 per page, end_id paging."""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx

SENTINEL_AUTHKEY = "SeNtInEl+Auth/Key=="  # contains '+', '/' and '=' like real authkeys
UID = "812345678"


def make_records(
    gacha_type: str, n: int, start_id: int, start: datetime, fives: dict[int, str], fours=None
) -> list[dict]:
    """Oldest-first records; `fives`/`fours` map a 1-based pull number to an item name."""
    fours = fours or {}
    out = []
    for i in range(1, n + 1):
        if i in fives:
            name, rank, kind = fives[i], "5", "Character" if gacha_type != "302" else "Weapon"
        elif i in fours:
            name, rank, kind = fours[i], "4", "Character"
        else:
            name, rank, kind = "Cool Steel", "3", "Weapon"
        out.append(
            {
                "uid": UID,
                "gacha_type": gacha_type,
                "item_id": "",
                "count": "1",
                "time": (start + timedelta(minutes=i)).strftime("%Y-%m-%d %H:%M:%S"),
                "name": name,
                "lang": "en-us",
                "item_type": kind,
                "rank_type": rank,
                "id": str(start_id + i),
            }
        )
    return out


class FakeHoyo:
    def __init__(self, records_by_type: dict[str, list[dict]]):
        # 301 queries also return 400 records, like the real API.
        self.by_type = {k: list(v) for k, v in records_by_type.items()}
        if "400" in self.by_type:
            self.by_type["301"] = sorted(
                self.by_type.get("301", []) + self.by_type.pop("400"), key=lambda r: int(r["id"])
            )
        self.calls: list[dict] = []
        self.fail_with: list[int] = []  # retcodes to return before succeeding
        self.enka: dict[str, tuple[int, dict]] = {}  # uid → (status, showcase JSON)
        self.enka_calls = 0
        self.map = None  # answers HoYoLAB map requests when set (see test_map.py)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "enka.network":
            self.enka_calls += 1
            uid = request.url.path.rstrip("/").rsplit("/", 1)[-1]
            status, body = self.enka.get(uid, (404, {}))
            return httpx.Response(status, json=body)
        if "/map_user/" in request.url.path:
            return self.map(request) if self.map else httpx.Response(404)
        params = dict(request.url.params)
        self.calls.append(params)
        if self.fail_with:
            code = self.fail_with.pop(0)
            return httpx.Response(200, json={"retcode": code, "message": "fail", "data": None})
        if params.get("authkey") != SENTINEL_AUTHKEY:
            return httpx.Response(
                200, json={"retcode": -100, "message": "authkey error", "data": None}
            )
        newest_first = sorted(
            self.by_type.get(params["gacha_type"], []), key=lambda r: -int(r["id"])
        )
        end_id = int(params.get("end_id", "0"))
        if end_id:
            newest_first = [r for r in newest_first if int(r["id"]) < end_id]
        size = int(params.get("size", "20"))
        page = newest_first[:size]
        return httpx.Response(
            200,
            json={
                "retcode": 0,
                "message": "OK",
                "data": {"page": "1", "size": str(size), "list": page, "region": "os_asia"},
            },
        )


def page_url(authkey: str = SENTINEL_AUTHKEY) -> str:
    from urllib.parse import quote

    return (
        "https://gs.hoyoverse.com/genshin/event/e20190909gacha-v3/index.html?win_mode=fullscreen"
        "&authkey_ver=1&sign_type=2&auth_appid=webview_gacha&init_type=301&gacha_id=abc"
        "&timestamp=1727000000&lang=en&device_type=pc&game_version=OSRELWin7.1.0_R1"
        f"&region=os_asia&authkey={quote(authkey, safe='')}&game_biz=hk4e_global#/log"
    )
