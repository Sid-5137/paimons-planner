import json

import pytest

from app.recommend.artifacts import Piece, optimize, rate, verdict, weights
from app.recommend.build import Profile
from app.sources.common import SourceError
from app.sources.good import Inventory, parse_good

CRIT_ATK = Profile(
    role="dps",
    scaling="atk",
    key_talents=("skill", "burst"),
    sands=("atk_pct",),
    goblet=("pyro_dmg",),
    circlet=("crit_rate", "crit_dmg"),
    energy_recharge=120,
    crit=True,
    sets=("Crimson Witch of Flames",),
)
HP_HEALER = Profile(
    role="healer",
    scaling="hp",
    key_talents=("burst",),
    sands=("hp_pct",),
    goblet=("hp_pct",),
    circlet=("healing_bonus", "hp_pct"),
    energy_recharge=150,
    crit=False,
)


def piece(
    id,
    slot=5,
    main="crit_rate",
    subs=(),
    level=20,
    rarity=5,
    set="Crimson Witch of Flames",
    location=None,
):
    return Piece(
        id=id,
        slot=slot,
        set=set,
        rarity=rarity,
        level=level,
        main=main,
        subs=tuple(subs),
        location=location,
    )


GREAT = (("crit_dmg", 21.8), ("atk_pct", 14.0), ("energy_recharge", 5.2), ("atk_flat", 19.0))
POOR = (("hp_flat", 500.0), ("def_pct", 14.6), ("def_flat", 40.0), ("elemental_mastery", 16.0))


def test_weights_follow_the_profile():
    w = weights(CRIT_ATK)
    assert w["crit_rate"] == w["crit_dmg"] == w["atk_pct"] == 1.0 and w["hp_pct"] == 0.0
    h = weights(HP_HEALER)
    assert h["hp_pct"] == 1.0 and h["crit_rate"] == 0.0 and h["energy_recharge"] > 0.5


def test_rating_counts_useful_rolls_and_checks_the_main_stat():
    good = rate(piece("a", subs=GREAT), CRIT_ATK)
    bad = rate(piece("b", subs=POOR), CRIT_ATK)
    assert good.grade in ("S", "A") and good.useful[0] == "crit_dmg"
    assert bad.grade == "D"
    wrong_main = rate(piece("c", main="hp_pct", subs=GREAT), CRIT_ATK)
    assert not wrong_main.main_ok and wrong_main.grade == "D"


def test_unlevelled_pieces_are_projected():
    fresh = rate(piece("a", subs=GREAT[:3], level=0), CRIT_ATK)
    assert fresh.projected > fresh.rolls


def test_lower_rarity_is_graded_against_its_own_best():
    four = rate(
        piece(
            "a",
            rarity=4,
            level=16,
            subs=(("crit_dmg", 17.4), ("atk_pct", 11.2), ("crit_rate", 5.6)),
        ),
        CRIT_ATK,
    )
    assert four.grade in ("S", "A", "B")


def test_optimizer_swaps_only_when_the_account_gains():
    # The carry wears a poor circlet; a support who doesn't use crit wears a great one.
    pieces = [
        piece("carry", subs=POOR, location="Diluc"),
        piece("support", subs=GREAT, location="Barbara", main="hp_pct"),
        piece("crit", subs=GREAT, location="Barbara-not-dressed"),
    ]
    after = optimize([("Diluc", CRIT_ATK), ("Barbara", HP_HEALER)], pieces)
    assert after["Diluc"][5].id == "crit"  # the spare crit circlet goes to the carry
    assert after["Barbara"][5].id == "support"  # Barbara keeps her HP% circlet
    # Nothing to gain → nothing moves.
    same = optimize([("Diluc", CRIT_ATK)], [piece("x", subs=GREAT, location="Diluc")])
    assert same["Diluc"][5].id == "x"


def test_verdicts():
    candidates = [("Diluc", CRIT_ATK)]
    assert verdict(piece("a", subs=GREAT), candidates)["verdict"] == "keep"
    assert verdict(piece("b", subs=GREAT[:3], level=0), candidates)["verdict"] == "level"
    assert verdict(piece("c", subs=POOR), candidates)["verdict"] == "fodder"
    assert verdict(piece("d", main="healing_bonus", subs=GREAT), candidates)["for"] is None


GOOD_FILE = {
    "format": "GOOD",
    "version": 2,
    "source": "Inventory_Kamera",
    "characters": [
        {
            "key": "KaedeharaKazuha",
            "level": 90,
            "constellation": 0,
            "ascension": 6,
            "talent": {"auto": 1, "skill": 9, "burst": 9},
        },
        {
            "key": "TravelerAnemo",
            "level": 80,
            "constellation": 6,
            "ascension": 5,
            "talent": {"auto": 1, "skill": 6, "burst": 6},
        },
        {"key": "NotACharacter", "level": 1},
    ],
    "weapons": [{"key": "WolfsGravestone", "level": 90, "refinement": 1, "location": "Diluc"}],
    "artifacts": [
        {
            "setKey": "CrimsonWitchOfFlames",
            "slotKey": "circlet",
            "level": 20,
            "rarity": 5,
            "mainStatKey": "critRate_",
            "location": "Diluc",
            "lock": True,
            "substats": [{"key": "critDMG_", "value": 21.8}, {"key": "atk_", "value": 14}],
        },
        {
            "setKey": "ViridescentVenerer",
            "slotKey": "sands",
            "level": 0,
            "rarity": 5,
            "mainStatKey": "eleMas",
            "location": "",
            "substats": [{"key": "enerRech_", "value": 5.2}],
        },
    ],
    "materials": {"Mora": 1000000},
}


def good(data) -> Inventory:
    return parse_good(
        json.dumps(data).encode(),
        ["Kaedehara Kazuha", "Diluc"],
        ["Wolf's Gravestone"],
        ["Crimson Witch of Flames", "Viridescent Venerer"],
    )


def test_parse_good_matches_names_and_stats():
    inv = good(GOOD_FILE)
    assert [c["name"] for c in inv.characters] == ["Kaedehara Kazuha", "Traveler"]
    assert inv.characters[0]["talents"] == {"normal": 1, "skill": 9, "burst": 9}
    assert inv.weapons[0] == {
        "name": "Wolf's Gravestone",
        "level": 90,
        "refinement": 1,
        "location": "Diluc",
    }
    circlet, sands = inv.artifacts
    assert (circlet.set, circlet.slot, circlet.main, circlet.location) == (
        "Crimson Witch of Flames",
        5,
        "crit_rate",
        "Diluc",
    )
    assert circlet.subs == (("crit_dmg", 21.8), ("atk_pct", 14.0)) and circlet.locked
    assert sands.location is None and sands.main == "elemental_mastery"
    assert inv.unknown == ["NotACharacter"] and inv.materials == {"Mora": 1000000}
    assert Inventory.from_json(inv.to_json()) == inv


@pytest.mark.parametrize(
    "raw, code",
    [
        (b"not json", "bad_file"),
        (b'{"format": "UIGF"}', "not_good"),
        (b'{"format": "GOOD", "characters": [], "artifacts": []}', "empty"),
    ],
)
def test_parse_good_rejects_bad_files(raw, code):
    with pytest.raises(SourceError) as err:
        parse_good(raw, [], [], [])
    assert err.value.code == code
