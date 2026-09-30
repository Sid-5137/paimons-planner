from pathlib import Path

import pytest

from app.gamedata.catalog import Catalog
from app.recommend.sets import Wearer, candidates, suggest

DATA = Path(__file__).resolve().parents[2] / "data"


@pytest.fixture(scope="module")
def catalog():
    return Catalog.load(DATA)


def pick(catalog, **kw) -> tuple[str, ...]:
    return suggest(Wearer(**kw), catalog.artifact_sets, catalog.artifact_rules)


def test_element_sets_for_damage_dealers(catalog):
    assert pick(catalog, element="Pyro", scaling="atk", role="dps")[0] == "Crimson Witch of Flames"
    assert pick(catalog, element="Cryo", scaling="atk", role="dps")[0] == "Blizzard Strayer"
    assert pick(catalog, element="Dendro", scaling="em", role="sub_dps")[0] == "Deepwood Memories"


def test_role_sets(catalog):
    assert pick(catalog, element="Anemo", scaling="em", role="support")[0] == "Viridescent Venerer"
    healer = pick(catalog, element="Hydro", scaling="hp", role="healer")[0]
    assert healer in ("Maiden Beloved", "Ocean-Hued Clam", "Song of Days Past")
    assert pick(catalog, element="Geo", scaling="hp", role="shielder")[0] == (
        "Tenacity of the Millelith"
    )
    burst_dps = pick(catalog, element="Electro", scaling="atk", role="dps", burst_cost=90)
    assert burst_dps[0] == "Emblem of Severed Fate"


def test_kit_mechanics_pick_their_sets(catalog):
    nightsoul = pick(catalog, element="Pyro", scaling="atk", role="dps", team={"nightsoul": True})
    assert nightsoul[0] == "Obsidian Codex"
    lunar = pick(catalog, element="Hydro", scaling="hp", role="sub_dps", team={"moonsign": True})
    assert any(w in lunar[0] for w in ("Moon", "Sky"))  # a Lunar set
    # Without the mechanic, Lunar and Stellar sets aren't suggested for a Pyro carry.
    plain = pick(catalog, element="Pyro", scaling="atk", role="dps")
    lunar_or_stellar = {"Heart of the Furnace", "Scarlet Proof", "Night of the Sky's Unveiling"}
    assert not set(plain) & lunar_or_stellar


def test_unobtainable_and_off_sets_are_never_picked(catalog):
    names = {s["name"] for s in candidates(catalog.artifact_sets, catalog.artifact_rules)}
    assert "Glacier and Snowfield" not in names and "Thundersoother" not in names
    assert "Resolution of Sojourner" not in names  # a 4★ set
    cryo = pick(catalog, element="Cryo", scaling="atk", role="dps")
    assert "Pale Flame" not in cryo  # physical set, not for a Cryo attacker


def test_derived_profiles_get_sets_and_curated_ones_keep_theirs(catalog):
    assert catalog.profile_for("Diluc", "Pyro").sets == catalog.profiles["Diluc"].sets
    derived = catalog.profile_for("Skirk", "Cryo")
    assert derived.source == "derived" and derived.sets
    assert catalog.profile_for("Skirk", "Cryo") is derived  # cached
