from app.recommend.build import (
    Profile,
    check_build,
    derive_profile,
    investment,
    level_cap,
    map_talents,
    next_steps,
    potential,
    stat_key,
    talent_cap,
)

DPS = Profile(
    role="dps",
    scaling="atk",
    key_talents=("skill", "burst"),
    sands=("atk_pct",),
    goblet=("pyro_dmg",),
    circlet=("crit_rate", "crit_dmg"),
    energy_recharge=120,
    crit=True,
    source="curated",
)


def artifact(slot, main_name, main_value, level=20, rarity=5, set_name="Crimson Witch of Flames"):
    return {
        "slot": slot,
        "slot_name": "",
        "name": "",
        "set": set_name,
        "rarity": rarity,
        "level": level,
        "main_stat": {"name": main_name, "value": main_value},
        "sub_stats": [],
    }


def char(level=80, weapon_level=80, talents=(1, 8, 8), artifacts=None, stats=None, **extra):
    good = [
        artifact(1, "HP", "4780"),
        artifact(2, "ATK", "311"),
        artifact(3, "ATK", "46.6%"),
        artifact(4, "Pyro DMG Bonus", "46.6%"),
        artifact(5, "CRIT Rate", "31.1%"),
    ]
    return {
        "name": "Diluc",
        "element": "Pyro",
        "rarity": 5,
        "level": level,
        "constellation": 0,
        "weapon": {
            "name": "Wolf's Gravestone",
            "rarity": 5,
            "level": weapon_level,
            "refinement": 1,
        },
        "talents": [
            {"name": "Tempered Sword", "level": talents[0]},
            {"name": "Searing Onslaught", "level": talents[1]},
            {"name": "Dawn", "level": talents[2]},
        ],
        "artifacts": good if artifacts is None else artifacts,
        "stats": stats or {"CRIT Rate": "60.0%", "CRIT DMG": "130.0%", "Energy Recharge": "120.0%"},
        **extra,
    }


def test_stat_key_tells_percent_from_flat():
    assert stat_key("HP", "3155") == "hp_flat"
    assert stat_key("HP", "11.1%") == "hp_pct"
    assert stat_key("ATK", "46.6%") == "atk_pct"
    assert stat_key("Pyro DMG Bonus", "46.6%") == "pyro_dmg"
    assert stat_key("Physical DMG Bonus", "58.3%") == "physical_dmg"
    assert stat_key("Energy Recharge", "51.8%") == "energy_recharge"


def test_caps():
    assert level_cap(45) == 80 and level_cap(50) == 90 and level_cap(10) == 20
    assert talent_cap(90) == 10 and talent_cap(70) == 6 and talent_cap(40) == 1


def test_a_finished_build_scores_s():
    check = check_build(char(level=90, weapon_level=90, talents=(1, 9, 9)), DPS, adventure_rank=55)
    assert check.grade == "S" and check.findings == []


def test_lagging_weapon_and_wrong_sands_are_flagged():
    arts = char()["artifacts"]
    arts[2] = artifact(3, "DEF", "58.3%")
    check = check_build(char(weapon_level=50, artifacts=arts), DPS, adventure_rank=55)
    messages = " ".join(f.message for f in check.findings)
    assert "Level Wolf's Gravestone to 80 (now 50)" in messages
    assert "Sands has DEF%" in messages
    assert check.findings[0].severity == "high"  # most important first


def test_early_and_unbuilt_characters_are_not_graded():
    early = check_build(char(level=20, weapon_level=20), DPS, adventure_rank=45)
    assert early.status == "early" and early.grade == "-"
    unbuilt = check_build(char(level=1, weapon_level=1, artifacts=[]), DPS, adventure_rank=45)
    assert unbuilt.status == "unbuilt"


def test_talents_behind_and_level_below_ar_cap():
    check = check_build(char(level=70, weapon_level=70, talents=(1, 3, 3)), DPS, adventure_rank=45)
    messages = " ".join(f.message for f in check.findings)
    assert "Elemental Skill 3→6" in messages and "Elemental Burst 3→6" in messages
    assert "Level Diluc to 80 (now 70)" in messages


def test_low_energy_recharge_and_lopsided_crit():
    stats = {"CRIT Rate": "70.0%", "CRIT DMG": "80.0%", "Energy Recharge": "100.0%"}
    profile = Profile(**{**DPS.__dict__, "energy_recharge": 160})
    check = check_build(char(stats=stats), profile, adventure_rank=55)
    messages = " ".join(f.message for f in check.findings)
    assert "Energy Recharge is 100%" in messages
    assert "lopsided" in messages


def test_empty_slots():
    check = check_build(char(artifacts=char()["artifacts"][:2]), DPS, adventure_rank=55)
    assert any("Sands, Goblet, Circlet" in f.message for f in check.findings)


def test_talents_mapped_by_name_even_with_extra_skills():
    mona = {
        "talents": [
            {"name": "Ripple of Fate", "level": 1},
            {"name": "Mirror Reflection of Doom", "level": 2},
            {"name": "Illusory Torrent", "level": 1},
            {"name": "Stellaris Phantasm", "level": 5},
        ]
    }
    names = {
        "normal": "Ripple of Fate",
        "skill": "Mirror Reflection of Doom",
        "burst": "Stellaris Phantasm",
    }
    assert map_talents(mona, names) == {"normal": 1, "skill": 2, "burst": 5}


def test_derived_profile_for_an_hp_healer():
    p = derive_profile({"scaling": "hp", "heals": True, "shields": False, "burst_cost": 80})
    assert p.role == "healer" and "healing_bonus" in p.circlet and not p.crit
    assert p.energy_recharge == 160 and "energy_recharge" in p.sands


def test_next_steps_prioritise_used_characters():
    main = char(level=80, weapon_level=50)
    side = {**char(level=50, weapon_level=20), "name": "Amber", "rarity": 4}
    early = {**char(level=20, weapon_level=1), "name": "Layla"}
    checked = [(c, check_build(c, DPS, adventure_rank=55)) for c in (side, main, early)]
    steps = next_steps(checked)
    assert steps[0]["character"] == "Diluc"
    assert all(s["character"] != "Layla" for s in steps)


def _invest(c):
    return investment(c, DPS, check_build(c, DPS))


def test_investment_counts_weapon_talents_and_artifacts_not_just_level():
    built = char(level=70, weapon_level=70, talents=(1, 6, 6))
    bare = char(
        level=70,
        weapon_level=30,
        talents=(1, 1, 1),
        artifacts=[artifact(s, "HP", "717", level=0, rarity=3) for s in range(1, 6)],
    )
    assert _invest(built) > _invest(bare) + 0.15
    assert _invest(char(level=90, weapon_level=90, talents=(1, 10, 10))) > _invest(built)
    unbuilt = char(level=1, weapon_level=1, artifacts=[])
    assert _invest(unbuilt) == 0.0


def test_constellations_and_traveler_kit():
    c0 = _invest(char(level=70))
    c2 = _invest(char(level=70, constellation=2))
    assert round(c2 - c0, 3) == 0.06  # 5★: +0.03 per constellation
    traveler = _invest({**char(level=70), "name": "Traveler"})
    assert traveler < c0  # a 5★ in the data, but a 4★-strength kit


def test_potential_is_a_well_built_character_at_the_level_cap():
    at_80 = potential(5, 0, 80)
    assert potential(5, 0, 90) > at_80 > potential(5, 0, 60)
    assert potential(5, 0, 80) > potential(4, 0, 80)
    assert _invest(char(level=40, weapon_level=40, talents=(1, 1, 1))) < at_80
