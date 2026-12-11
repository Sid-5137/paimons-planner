"""The Map page: HoYoLAB's map data (faked), ticked-off spots and Battle Chronicle progress."""

import asyncio

import genshin
import httpx
import pytest
from fake_hoyo import UID
from sqlmodel import Session
from test_linking import linked_client  # noqa: F401  (fixture)

from app.services.map_data import (
    REFRESH_SECONDS,
    STRIDE,
    MapStore,
    all_found,
    explored_areas,
    load_config,
)
from app.settings import REPO_DIR
from app.sources import hoyolab
from app.sources.common import SourceError
from app.storage import repository as repo
from app.storage.db import get_engine

TILE_VERSION = "eea752b746ae1f2e0c1988a574f2b7b0"


class FakeMap:
    """Answers the HoYoLAB Interactive Map's public API like the real one (2026-10)."""

    def __init__(self):
        self.calls: list[str] = []
        self.down = False
        self.common_chests = 2

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.split("/ys_obc/", 1)[1]
        params = dict(request.url.params)
        self.calls.append(path)
        if self.down:
            return httpx.Response(502, text="bad gateway")
        data = self.answer(path, params)
        if data is None:
            return httpx.Response(404, text="404 page not found")
        return httpx.Response(200, json={"retcode": 0, "message": "OK", "data": data})

    def answer(self, path: str, params: dict):
        group = params.get("label_ids")
        if path == "v1/map/list":
            return {"list": [{"id": 2, "is_refresh": False}], "all_map_list": []}
        if path == "v3/map/info":
            return {
                "info": {
                    "id": 2,
                    "name": "Teyvat Interactive Map",
                    "detail_v2": {
                        "total_size": [36864, 18432],
                        "padding": [7625, 37],
                        "origin": [24206, 8918],
                        "map_version": TILE_VERSION,
                        "min_zoom": -3,
                        "max_zoom": 0,
                        "original_map_size": [21613, 18358],
                    },
                }
            }
        if path == "v2/map/label/tree":
            icon = "https://act-webstatic.hoyoverse.com/map_manage/x.png"
            return {
                "tree": [
                    {
                        "id": 13,
                        "name": "Chests",
                        "children": [
                            {"id": 17, "name": "Common Chest", "icon": icon},
                            {"id": 44, "name": "Exquisite Chest", "icon": "http://evil.example/x"},
                        ],
                    },
                    {
                        "id": 186,
                        "name": "Puzzle Chest",
                        "children": [{"id": 8, "name": "Mondstadt", "icon": icon}],
                    },
                    {"id": 51, "name": "Experience", "children": [{"id": 52, "name": "Nothing"}]},
                ]
            }
        if path == "v3/map/point/list" and group == "13":
            chests = [self.point(100 + i, 17, -537.6 + i, 747.2) for i in range(self.common_chests)]
            hidden = {**self.point(199, 44, 0, 0), "display_state": 2}
            return {"point_list": [*chests, hidden]}
        if path == "v3/map/point/list" and group == "186":
            return {
                "point_list": [
                    self.point(332, 8, -537, 747),
                    {**self.point(333, 8, 10, 20), "point_group": {"group_id": 1, "floor_id": 347}},
                ]
            }
        if path == "v3/map/point/list":
            return {"point_list": []}
        if path == "v2/map/point_group":
            return {"list": [{"id": 1, "floors": [{"id": 347, "floor_name": "Hanging  Corridor"}]}]}
        if path == "v1/map/point/info":
            return {
                "info": {
                    "id": int(params["point_id"]),
                    "content": " Northwest of Ridge Watch domain ",
                    "img": "https://upload-static.hoyoverse.com/wiki-ys-map/shot.png",
                }
            }
        return None

    @staticmethod
    def point(pid, label, x, y):
        return {
            "id": pid,
            "label_id": label,
            "x_pos": x,
            "y_pos": y,
            "display_state": 1,
            "area_id": 1,
            "z_level": 0,
            "point_group": None,
        }


@pytest.fixture
def fake_map(fake):
    fake.map = FakeMap()
    return fake.map


def make_account(uid: str = UID) -> None:
    with Session(get_engine()) as s:
        repo.ensure_local_profile(s)
        repo.get_or_create_account(s, "local", uid, None)


def test_config_names_real_categories():
    config = load_config(REPO_DIR / "data")
    assert config.layers[0]["key"] == "shrines" and config.layers[0]["show"]
    assert config.stats()[17] == "common_chest_number"
    assert 186 in config.groups and 13 in config.groups  # shrines and chests get fetched


def test_maps_and_spots(client, fake_map):
    r = client.get("/api/map")
    assert r.status_code == 200, r.text
    body = r.json()
    teyvat = body["maps"][0]
    assert teyvat["name"] == "Teyvat" and teyvat["origin"] == [24206, 8918]
    assert teyvat["tiles"].endswith(f"/map/2/{TILE_VERSION}/")
    assert [layer["key"] for layer in body["layers"]][:2] == ["shrines", "chests"]

    r = client.get("/api/map/2")
    assert r.status_code == 200 and "max-age" in r.headers["cache-control"]
    spots = r.json()
    labels = {lab["id"]: lab for lab in spots["labels"]}
    assert labels[17]["count"] == 2 and labels[17]["icon"].startswith("https://act-webstatic")
    assert 44 not in labels  # its only spot is hidden on HoYoLAB
    assert 51 not in labels and 52 not in labels  # nothing to show in that group
    assert spots["points"]["17"] == [100, -538, 747, 0, 1, 101, -537, 747, 0, 1]
    assert spots["points"]["8"] == [332, -537, 747, 0, 1, 333, 10, 20, 347, 1]
    assert spots["floors"] == {"347": "Hanging Corridor"} and spots["stride"] == STRIDE

    fetched = len(fake_map.calls)
    client.get("/api/map/2")
    client.get("/api/map")
    assert len(fake_map.calls) == fetched  # served from the cache
    assert client.get("/api/map/99").status_code == 404


def test_an_unchanged_map_is_not_sent_again(client, fake_map):
    first = client.get("/api/map/2")
    tag = first.headers["etag"]
    again = client.get("/api/map/2", headers={"if-none-match": tag})
    assert again.status_code == 304 and not again.content
    assert client.get("/api/map/2", headers={"if-none-match": 'W/"old"'}).json() == first.json()


def test_spot_note_and_unsafe_images(client, fake_map):
    note = client.get("/api/map/2/spots/332").json()
    assert note == {
        "note": "Northwest of Ridge Watch domain",
        "image": "https://upload-static.hoyoverse.com/wiki-ys-map/shot.png",
    }
    calls = len(fake_map.calls)
    client.get("/api/map/2/spots/332")
    assert len(fake_map.calls) == calls
    # Only spots the map shows: anything else isn't fetched from HoYoLAB.
    assert client.get("/api/map/2/spots/999999").status_code == 404
    assert len(fake_map.calls) == calls


def test_hoyolab_down_is_a_friendly_error(client, fake_map):
    fake_map.down = True
    r = client.get("/api/map")
    assert r.status_code == 503 and "HoYoLAB map" in r.json()["message"]


def test_old_copy_is_served_while_a_fresh_one_loads(tmp_path):
    fake = FakeMap()
    now = [1_000_000.0]
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    store = MapStore(http, tmp_path / "map", load_config(REPO_DIR / "data"), clock=lambda: now[0])

    async def scenario():
        first = await store.snapshot(2)
        assert first["labels"][1]["count"] == 2
        fake.common_chests = 3
        now[0] += REFRESH_SECONDS + 1
        stale = await store.snapshot(2)  # answered at once from the old copy
        assert len(stale["points"]["17"]) == 2 * STRIDE
        await asyncio.gather(*store._background)
        fresh = await store.snapshot(2)
        assert len(fresh["points"]["17"]) == 3 * STRIDE

        # A refresh that fails keeps the old copy.
        fake.down = True
        now[0] += REFRESH_SECONDS + 1
        await store.snapshot(2)
        await asyncio.gather(*store._background)
        assert len((await store.snapshot(2))["points"]["17"]) == 3 * STRIDE

    asyncio.run(scenario())
    # A restart reads the saved copy instead of asking HoYoLAB again.
    fake.down = True
    again = MapStore(http, tmp_path / "map", load_config(REPO_DIR / "data"), clock=lambda: now[0])
    assert len(asyncio.run(again.snapshot(2))["points"]["17"]) == 3 * STRIDE


def test_ticking_spots_off(client, fake_map):
    make_account()
    view = client.get(f"/api/accounts/{UID}/map").json()
    assert view == {
        "linked": False,
        "done": {},
        "progress": None,
        "progress_error": None,
        "left": {"map": 2, "areas": [], "names": [], "all_found": []},
    }

    r = client.put(f"/api/accounts/{UID}/map/done", json={"map_id": 2, "point_ids": [332, 100]})
    assert r.json()["done"] == {"2": [100, 332]}
    client.put(f"/api/accounts/{UID}/map/done", json={"map_id": 2, "point_ids": [332, 100]})
    client.put(
        f"/api/accounts/{UID}/map/done", json={"map_id": 2, "point_ids": [100], "done": False}
    )
    assert client.get(f"/api/accounts/{UID}/map").json()["done"] == {"2": [332]}

    too_many = {"map_id": 2, "point_ids": list(range(2001))}
    assert client.put(f"/api/accounts/{UID}/map/done", json=too_many).status_code == 422
    assert client.get("/api/accounts/700000009/map").status_code == 404

    # Ticks go with the account.
    client.delete(f"/api/accounts/{UID}")
    make_account()
    assert client.get(f"/api/accounts/{UID}/map").json()["done"] == {}


def test_linked_account_shows_battle_chronicle_progress(linked_client, fake, monkeypatch):  # noqa: F811
    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    link = c.post("/api/link/cookies", json={"cookies": cookies}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")
    view = c.get(f"/api/accounts/{UID}/map").json()
    assert view["linked"] and view["progress_error"] is None
    progress = view["progress"]
    assert progress["have"] == {"17": 900, "45": 40, "5": 66}
    assert progress["regions"][0]["name"] == "Mondstadt"

    # A hidden Battle Chronicle is remembered as a message, not asked again on every visit.
    async def hidden(cookies, uid):
        raise SourceError("hidden", hoyolab.PROGRESS_HIDDEN)

    monkeypatch.setattr(hoyolab, "fetch_progress", hidden)
    c.post(f"/api/link/{link['id']}/sync")
    view = c.get(f"/api/accounts/{UID}/map").json()
    assert view["progress"] is None and "Battle Chronicle" in view["progress_error"]


def test_progress_reads_raw_counters_and_never_touches_privacy(monkeypatch):
    calls = []

    class FakeClient:
        async def _request_genshin_record(self, endpoint, uid, **kwargs):
            calls.append(endpoint)
            return {
                "stats": {
                    "anemoculus_number": 66,
                    "cryoculus_number": 12,
                    "spiral_abyss": "12-3",
                    "full_fetter_avatar_num": 9,
                },
                "world_explorations": [
                    {
                        "id": 9,
                        "parent_id": 0,
                        "name": "Fontaine",
                        "exploration_percentage": 873,
                        "area_exploration_list": [
                            {"name": "Court", "exploration_percentage": 1000}
                        ],
                    }
                ],
            }

        async def update_settings(self, *a, **k):  # pragma: no cover
            raise AssertionError("privacy settings must never change")

    monkeypatch.setattr(hoyolab, "make_client", lambda *a, **k: FakeClient())
    out = asyncio.run(hoyolab.fetch_progress({"ltoken_v2": "x", "ltuid_v2": "1"}, UID))
    assert calls == ["index"]
    assert out["stats"] == {"anemoculus_number": 66, "cryoculus_number": 12}
    assert out["regions"][0]["explored"] == 87.3
    assert out["regions"][0]["areas"] == [{"name": "Court", "explored": 100.0}]

    class Hidden(FakeClient):
        async def _request_genshin_record(self, endpoint, uid, **kwargs):
            raise genshin.errors.DataNotPublic({"retcode": 10102})

    monkeypatch.setattr(hoyolab, "make_client", lambda *a, **k: Hidden())
    with pytest.raises(SourceError) as err:
        asyncio.run(hoyolab.fetch_progress({"ltoken_v2": "x", "ltuid_v2": "1"}, UID))
    assert err.value.code == "hidden"


def test_an_old_cache_is_fetched_again(tmp_path):
    folder = tmp_path / "map"
    folder.mkdir()
    (folder / "map-2.json").write_text('{"fetched": 9e12, "labels": [], "points": {}}')
    fake = FakeMap()
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    store = MapStore(http, folder, load_config(REPO_DIR / "data"))
    snapshot = asyncio.run(store.snapshot(2))
    assert len(snapshot["points"]["17"]) == 2 * STRIDE  # not the old, empty copy


REGIONS = [
    {"id": 1, "parent": 0, "name": "Mondstadt", "explored": 100.0},
    {"id": 3, "parent": 0, "name": "Dragonspine", "explored": 100.0},
    {"id": 2, "parent": 0, "name": "Liyue", "explored": 100.0},
    {"id": 6, "parent": 0, "name": "The Chasm", "explored": 100.0},
    {"id": 7, "parent": 6, "name": "The Chasm: Underground Mines", "explored": 91.0},
    {"id": 10, "parent": 0, "name": "Chenyu  vale", "explored": 100.0},
    {"id": 4, "parent": 0, "name": "Inazuma", "explored": 97.2},
]


def test_explored_areas_need_every_region_and_sub_region():
    areas = load_config(REPO_DIR / "data").explored_areas
    # Mondstadt and Dragonspine done; Liyue waits for the Chasm's mines; Inazuma isn't 100%.
    assert explored_areas(REGIONS, areas) == [1]
    without_dragonspine = [r for r in REGIONS if r["name"] != "Dragonspine"]
    assert explored_areas(without_dragonspine, areas) == []  # a missing region never counts
    mines_done = [{**r, "explored": 100.0} if r["id"] == 7 else r for r in REGIONS]
    assert explored_areas(mines_done, areas) == [1, 2]
    assert explored_areas([], areas) == []


def test_all_found_needs_an_exact_count():
    stats = {"anemoculus_number": 66, "geoculus_number": 140, "electroculus_number": 100}
    by_label = {5: "anemoculus_number", 6: "geoculus_number", 194: "electroculus_number"}
    totals = {5: 66, 6: 131, 194: 181}
    # 140 > 131: the maps miss some geoculi, so that proves nothing.
    assert all_found(stats, by_label, totals, {5, 6, 194}) == [5]
    assert all_found(stats, by_label, {}, {5}) == []


def test_linked_account_gets_what_the_chronicle_proves_done(linked_client, fake, monkeypatch):  # noqa: F811
    fake.map = FakeMap()
    progress = {
        "fetched_at": "2026-10-01T00:00:00Z",
        "stats": {"common_chest_number": 2},
        "regions": REGIONS,
    }

    async def fetch(cookies, uid):
        return progress

    monkeypatch.setattr(hoyolab, "fetch_progress", fetch)
    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    link = c.post("/api/link/cookies", json={"cookies": cookies}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")
    left = c.get(f"/api/accounts/{UID}/map").json()["left"]
    assert left == {"map": 2, "areas": [1], "names": ["Mondstadt"], "all_found": []}
