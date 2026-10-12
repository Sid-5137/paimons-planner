from pathlib import Path

import pytest

from app.gamedata.catalog import Catalog
from app.recommend.roles import classify

DATA = Path(__file__).resolve().parents[2] / "data"


@pytest.fixture(scope="module")
def catalog():
    return Catalog.load(DATA)


def kit(heals=False, shields=False, enables=(), **roles):
    return {"heals": heals, "shields": shields, "team": {"enables": list(enables)}, "roles": roles}


def test_on_field_kits_are_main_dps():
    infused = classify(kit(infusion=True, attack_focus=4), "Pyro")
    assert infused.role == "dps" and infused.name == "Main DPS"
    assert "Turns their own attacks into Pyro DMG." in infused.reasons
    stance = classify(kit(stance="Ninefold Mode", attack_focus=3))
    assert stance.role == "dps"


def test_off_field_kits_are_sub_dps():
    turret = classify(kit(coordinated=True, continuous=True))
    assert turret.role == "sub_dps" and "off_field" in turret.tags
    assert "Attacks alongside whoever is on the field." in turret.reasons


def test_healers_shielders_and_buffers_are_supports():
    healer = classify(kit(heals=True, buffer=True), "Pyro")
    assert healer.role == "support" and healer.tags[:2] == ("healer", "buffer")
    assert healer.engine_role(heals=True, shields=False) == "healer"
    shielder = classify(kit(shields=True, debuff=True))
    assert shielder.role == "support" and shielder.engine_role(False, True) == "shielder"
    battery = classify(kit(battery=True))
    assert battery.role == "support" and battery.tags == ("battery",)


def test_a_main_dps_heal_is_not_a_healer_tag():
    selfish = classify(kit(heals=True, infusion=True, stance="Paramita Papilio", attack_focus=4))
    assert selfish.role == "dps" and "healer" not in selfish.tags
    assert "Has healing in their kit (mostly for themselves)." in selfish.reasons


def test_converters_are_tagged():
    conv = classify(kit(coordinated=True, enables=["Stellar-Conduct", "Stellar-Swirl"]))
    assert "converter" in conv.tags
    assert "Turns on Stellar-Conduct, Stellar Swirl for the party." in conv.reasons


def test_our_roles_win_and_keep_the_kit_tags():
    by_profile = classify(kit(infusion=True, attack_focus=4), profile_role="healer")
    assert by_profile.role == "support" and by_profile.tags[0] == "healer"
    assert by_profile.source == "ours"
    by_file = classify(
        kit(coordinated=True, buffer=True), ours={"role": "support", "tags": ["buffer"]}
    )
    assert by_file.role == "support" and by_file.tags.count("buffer") == 1


def test_real_characters(catalog):
    def role(name, element=None):
        info = catalog.role_for(name, element)
        return info.role, set(info.tags)

    assert role("Vesna") == ("dps", {"converter"})
    assert role("Xingqiu")[0] == "sub_dps"
    assert role("Fischl") == ("sub_dps", {"off_field"})
    assert role("Bennett")[0] == "support" and "healer" in role("Bennett")[1]
    assert role("Zhongli")[0] == "support" and "shielder" in role("Zhongli")[1]
    assert role("Kaedehara Kazuha")[0] == "support"
    assert role("Hu Tao") == ("dps", set())
    assert role("Shikanoin Heizou")[0] == "dps"
    cryo = role("Traveler", "Cryo")
    assert cryo[0] == "sub_dps" and "converter" in cryo[1]


def test_every_character_gets_a_role(catalog):
    names = [i.name for i in catalog.items.values() if i.kind == "character"]
    roles = {catalog.role_for(n, None).role for n in names}
    assert len(names) > 100 and roles == {"dps", "sub_dps", "support"}
