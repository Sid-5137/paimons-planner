"""Enka.Network showcase lookup (Enka faked; tests never touch the network)."""

from pathlib import Path

from app.gamedata.catalog import Catalog
from app.sources.enka import normalize_showcase

DATA = Path(__file__).resolve().parents[2] / "data"
UID = "700000001"

DILUC = {
    "avatarId": 10000016,
    "propMap": {
        "4001": {"type": 4001, "ival": "0", "val": "80"},
        "1002": {"type": 1002, "val": "5"},
    },
    "talentIdList": [161, 162],
    "fightPropMap": {"2000": 17000.5, "2001": 2100.2, "20": 0.62, "22": 1.45, "23": 1.18, "28": 40},
    "skillLevelMap": {"10160": 1, "10161": 8, "10165": 7},
    "fetterInfo": {"expLevel": 10},
    "skillDepotId": 1601,
    "equipList": [
        {
            "itemId": 11502,  # a weapon id that may or may not exist; the name falls back to ""
            "weapon": {"level": 80, "promoteLevel": 5, "affixMap": {"111502": 1}},
            "flat": {
                "itemType": "ITEM_WEAPON",
                "rankLevel": 5,
                "weaponStats": [
                    {"appendPropId": "FIGHT_PROP_BASE_ATTACK", "statValue": 542},
                    {"appendPropId": "FIGHT_PROP_CRITICAL_HURT", "statValue": 88.2},
                ],
            },
        },
        {
            "itemId": 91234,
            "reliquary": {"level": 21, "mainPropId": 14001},
            "flat": {
                "itemType": "ITEM_RELIQUARY",
                "equipType": "EQUIP_DRESS",
                "rankLevel": 5,
                "icon": "UI_RelicIcon_15006_3",
                "reliquaryMainstat": {"mainPropId": "FIGHT_PROP_CRITICAL", "statValue": 31.1},
                "reliquarySubstats": [
                    {"appendPropId": "FIGHT_PROP_CRITICAL_HURT", "statValue": 21.8},
                    {"appendPropId": "FIGHT_PROP_ATTACK_PERCENT", "statValue": 9.9},
                    {"appendPropId": "FIGHT_PROP_HP", "statValue": 239},
                ],
            },
        },
    ],
}
TRAVELER = {
    "avatarId": 10000007,
    "propMap": {"4001": {"val": "70"}},
    "skillDepotId": 506,
    "equipList": [],
}
SHOWCASE = {
    "playerInfo": {
        "nickname": "Tester",
        "level": 57,
        "worldLevel": 8,
        "towerFloorIndex": 12,
        "towerLevelIndex": 3,
    },
    "avatarInfoList": [DILUC, TRAVELER, {"avatarId": 19999999, "propMap": {}}],
    "ttl": 60,
    "uid": UID,
}


def test_showcase_becomes_a_roster_like_hoyolab():
    catalog = Catalog.load(DATA)
    show = normalize_showcase(SHOWCASE, catalog)
    assert (show.nickname, show.adventure_rank, show.abyss, show.hidden) == (
        "Tester",
        57,
        "12-3",
        False,
    )
    diluc, traveler = show.characters  # the unknown id is skipped
    assert (diluc["name"], diluc["level"], diluc["constellation"], diluc["friendship"]) == (
        "Diluc",
        80,
        2,
        10,
    )
    assert diluc["talents"] == [
        {"name": "Tempered Sword", "level": 1},
        {"name": "Searing Onslaught", "level": 8},
        {"name": "Dawn", "level": 7},
    ]
    assert diluc["weapon"]["level"] == 80 and diluc["weapon"]["refinement"] == 2
    assert diluc["weapon"]["sub_stat"] == {"name": "CRIT DMG", "value": "88.2%"}
    circlet = diluc["artifacts"][0]
    crimson = next(
        s["name"] for s in catalog.artifact_sets if s["icon"].startswith("UI_RelicIcon_15006")
    )
    assert (circlet["slot"], circlet["level"], circlet["set"]) == (5, 20, crimson)
    assert circlet["main_stat"] == {"name": "CRIT Rate", "value": "31.1%"}
    assert {"name": "HP", "value": "239", "rolls": None} in circlet["sub_stats"]
    assert diluc["stats"]["CRIT Rate"] == "62.0%" and diluc["stats"]["Energy Recharge"] == "118.0%"
    assert (traveler["name"], traveler["element"]) == ("Traveler", "Geo")


def test_hidden_showcase():
    show = normalize_showcase(
        {"playerInfo": {"nickname": "Shy", "level": 30}, "ttl": 60}, Catalog.load(DATA)
    )
    assert show.hidden and show.characters == []


def test_lookup_endpoint_saves_the_showcase_and_respects_the_interval(client, fake):
    fake.enka[UID] = (200, SHOWCASE)
    r = client.post(f"/api/enka/{UID}")
    assert r.status_code == 200, r.text
    assert r.json()["characters"] == 2 and r.json()["nickname"] == "Tester"
    chars = client.get(f"/api/accounts/{UID}/characters").json()
    assert chars["source"] == "enka" and {c["name"] for c in chars["characters"]} == {
        "Diluc",
        "Traveler",
    }
    assert client.get(f"/api/accounts/{UID}/teams").status_code == 200
    again = client.post(f"/api/enka/{UID}").json()
    assert again["cached"] is True and fake.enka_calls == 1  # Enka isn't asked twice


def test_lookup_errors_are_friendly(client, fake):
    assert client.post("/api/enka/12ab").status_code == 400
    r = client.post("/api/enka/700000002")  # the fake answers 404
    assert r.status_code == 400 and r.json()["code"] == "not_found"
    fake.enka["700000003"] = (429, {})
    assert client.post("/api/enka/700000003").json()["code"] == "rate_limited"
