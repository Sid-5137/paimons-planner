from itertools import combinations

from app.recommend.teams import (
    Member,
    best_by_reaction,
    best_teams,
    focused_teams,
    score_team,
    team_jobs,
    teams_with_roles,
    what_if,
)

ENABLERS = {
    "Lunar-Charged": ["Ineffa", "Flins"],
    "Stellar-Swirl": ["Vesna", "Odette", "Sandrone"],
}


def m(name, element, role="sub_dps", power=0.8, support=3, **extra):
    return Member(name=name, element=element, role=role, power=power, support=support, **extra)


BARBARA = m("Barbara", "Hydro", "healer", heals=True)
DILUC = m("Diluc", "Pyro", "dps")
KAEYA = m("Kaeya", "Cryo")
XIANGLING = m("Xiangling", "Pyro")
SUCROSE = m("Sucrose", "Anemo", "support", rules=({"kind": "needs_swirl_partner"},))


def reasons(result):
    return " ".join(result.pros + result.cons)


def test_reactions_resonance_and_sustain_are_explained():
    r = score_team((DILUC, XIANGLING, BARBARA, SUCROSE), {})
    text = reasons(r)
    assert r.label == "Vaporize"
    assert "Pyro resonance" in text and "Barbara keeps the team alive" in text
    assert "Swirl spreads" in text


def test_no_sustain_and_two_on_field_carries_cost_points():
    noelle = m("Noelle", "Geo", "dps")
    r = score_team((DILUC, noelle, KAEYA, XIANGLING), {})
    assert "No healer or shield." in r.cons
    assert any("both want to be on the field" in c for c in r.cons)


def test_swirler_needs_something_to_swirl():
    geo = [m(f"Geo{i}", "Geo") for i in range(3)]
    r = score_team((SUCROSE, *geo), {})
    assert any("nothing to swirl" in c for c in r.cons)


def test_moonsign_characters_need_a_second_one_for_ascendant_gleam():
    lauma = m("Lauma", "Dendro", team={"moonsign": True, "ascendant_gleam": True})
    ineffa = m("Ineffa", "Electro", team={"moonsign": True, "enables": ["Lunar-Charged"]})
    alone = score_team((lauma, BARBARA, DILUC, KAEYA), ENABLERS)
    paired = score_team((lauma, ineffa, BARBARA, DILUC), ENABLERS)
    assert any("second Moonsign" in c for c in alone.cons)
    assert any("Ascendant Gleam" in p for p in paired.pros)
    assert paired.score > alone.score


def test_stellar_characters_need_an_enabler_and_elements():
    vesna = m("Vesna", "Anemo", "dps", team={"enables": ["Stellar-Swirl"]})
    vodyanitsa = m(
        "Vodyanitsa", "Hydro", "healer", heals=True, team={"wants_reactions": ["Stellar-Swirl"]}
    )
    without = score_team((vodyanitsa, DILUC, XIANGLING, SUCROSE), ENABLERS)
    assert any("needs Stellar Swirl" in c and "Vesna" in c for c in without.cons)
    with_it = score_team((vodyanitsa, vesna, KAEYA, XIANGLING), ENABLERS)
    assert with_it.label == "Stellar Swirl"
    assert any("Stellar Swirl is on (Vesna)" in p for p in with_it.pros)


def test_a_converter_replaces_the_base_reaction():
    ineffa = m("Ineffa", "Electro", team={"moonsign": True, "enables": ["Lunar-Charged"]})
    xingqiu = m("Xingqiu", "Hydro")
    r = score_team((ineffa, xingqiu, BARBARA, SUCROSE), ENABLERS)
    assert r.label == "Lunar-Charged"
    assert not any("Electro-Charged" in p for p in r.pros)
    plain = score_team((m("Fischl", "Electro"), xingqiu, BARBARA, SUCROSE), ENABLERS)
    assert plain.label == "Electro-Charged" and r.score > plain.score


def test_reactions_count_fully_only_through_the_main_damage_dealer():
    # Same elements; only who carries changes. Vaporize multiplies the trigger's own hit.
    pyro_carry = score_team((DILUC, BARBARA, m("Xingqiu", "Hydro"), SUCROSE), {})
    anemo_carry = score_team(
        (m("Wanderer", "Anemo", "dps", power=0.8), BARBARA, m("Xingqiu", "Hydro"), XIANGLING), {}
    )
    assert pyro_carry.label == "Vaporize"
    assert not any("doesn't take part" in c for c in pyro_carry.cons)
    assert any("Wanderer (the main damage dealer) doesn't take part" in c for c in anemo_carry.cons)


def test_stellar_swirl_wins_when_it_feeds_the_carry():
    # Cryo Traveler converts Cryo Swirl; Mizuki is built around Swirl and Stellar Swirl.
    traveler = m("Traveler", "Cryo", team={"enables": ["Stellar-Conduct", "Stellar-Swirl"]})
    mizuki = m(
        "Yumemizuki Mizuki",
        "Anemo",
        power=0.9,
        heals=True,
        team={"works_with_reactions": ["Stellar-Swirl"]},
    )
    stellar = score_team((mizuki, traveler, KAEYA, BARBARA), ENABLERS)
    assert stellar.label == "Stellar Swirl"
    assert any("Stellar Swirl is on (Traveler)" in p for p in stellar.pros)
    # Without the converter the same elements only make Freeze/Swirl and score lower.
    plain = score_team((mizuki, m("Chongyun", "Cryo"), KAEYA, BARBARA), ENABLERS)
    assert plain.label != "Stellar Swirl" and stellar.score > plain.score


def test_lunar_bloom_stops_hyperbloom_and_contributors_add_up():
    lauma = m("Lauma", "Dendro", team={"enables": ["Lunar-Bloom"], "moonsign": True})
    hyper = (m("Nahida", "Dendro"), m("Xingqiu", "Hydro"), m("Fischl", "Electro"), BARBARA)
    assert score_team(hyper, {}).label == "Hyperbloom"
    lunar = score_team((lauma, m("Xingqiu", "Hydro"), m("Fischl", "Electro"), BARBARA), {})
    assert lunar.label == "Lunar-Bloom" and not any("Hyperbloom" in p for p in lunar.pros)
    flins = m("Flins", "Electro", "dps", team={"enables": ["Lunar-Charged"]})
    two = score_team(
        (flins, m("Xingqiu", "Hydro"), m("Kazuha", "Anemo"), m("Zhongli", "Geo", shields=True)), {}
    )
    three = score_team(
        (flins, m("Xingqiu", "Hydro"), BARBARA, m("Zhongli", "Geo", shields=True)), {}
    )
    assert three.label == two.label == "Lunar-Charged"


def test_only_elements_rule():
    chev = m(
        "Chevreuse",
        "Pyro",
        "support",
        rules=(
            {
                "kind": "only_elements",
                "elements": ["Pyro", "Electro"],
                "reason": "only Pyro and Electro",
            },
        ),
    )
    raiden = m("Raiden", "Electro", "dps")
    good = score_team((chev, raiden, XIANGLING, m("Fischl", "Electro")), {})
    bad = score_team((chev, raiden, XIANGLING, BARBARA), {})
    assert "only Pyro and Electro" in good.pros
    assert "only Pyro and Electro" in bad.cons


def test_best_teams_are_varied_and_what_if_pair_beats_single():
    roster = [DILUC, XIANGLING, BARBARA, SUCROSE, KAEYA, m("Lisa", "Electro"), m("Amber", "Pyro")]
    teams = best_teams(roster, ENABLERS, k=3)
    assert len(teams) == 3
    for i, a in enumerate(teams):
        for b in teams[i + 1 :]:
            assert len(set(a.members) & set(b.members)) <= 2
    vesna = m("Vesna", "Anemo", power=0.85, support=6, team={"enables": ["Stellar-Swirl"]})
    vody = m(
        "Vodyanitsa",
        "Hydro",
        "healer",
        power=0.85,
        heals=True,
        team={"wants_reactions": ["Stellar-Swirl"]},
    )
    alone = what_if(roster, [vody], ENABLERS)
    pair = what_if(roster, [vody, vesna], ENABLERS)
    assert pair["after"].score > alone["after"].score
    assert set(pair["after"].members) >= {"Vesna", "Vodyanitsa"}


def test_best_teams_can_be_built_around_chosen_characters():
    roster = [DILUC, XIANGLING, BARBARA, SUCROSE, KAEYA, m("Lisa", "Electro"), m("Amber", "Pyro")]
    teams = best_teams(roster, ENABLERS, k=3, must=(KAEYA, BARBARA))
    assert teams and all({"Kaeya", "Barbara"} <= set(t.members) for t in teams)
    assert best_teams(roster[:3], ENABLERS, must=(DILUC,)) == []  # not enough for 4


def test_low_level_characters_are_called_out():
    iansan = m("Iansan", "Electro", "sub_dps", power=0.2, level=20)
    r = score_team((DILUC, XIANGLING, BARBARA, iansan), {})
    assert "Iansan is only level 20." in r.cons
    assert not any(
        "only level" in c for c in score_team((DILUC, XIANGLING, BARBARA, KAEYA), {}).cons
    )


def test_underbuilt_members_are_called_out_and_cost_points():
    weak_mona = m("Mona", "Hydro", "support", power=0.3, support=7, level=50)
    built_barbara = m("Barbara", "Hydro", "healer", power=0.8, heals=True, level=70)
    with_weak = score_team((DILUC, XIANGLING, weak_mona, KAEYA), {})
    with_built = score_team((DILUC, XIANGLING, built_barbara, KAEYA), {})
    assert "Mona needs more investment (weapon, talents or artifacts)." in with_weak.cons
    assert with_built.score > with_weak.score


def test_resonance_points_differ_by_element():
    pyro = score_team((DILUC, XIANGLING, BARBARA, KAEYA), {})
    anemo = score_team((m("Venti", "Anemo"), m("Sayu", "Anemo"), BARBARA, KAEYA), {})
    assert "Pyro resonance: more ATK." in pyro.pros
    assert "Anemo resonance: faster cooldowns." in anemo.pros


def test_best_team_for_each_reaction_is_exact_and_sorted():
    traveler = m(
        "Traveler", "Cryo", power=0.7, team={"enables": ["Stellar-Conduct", "Stellar-Swirl"]}
    )
    mizuki = m(
        "Yumemizuki Mizuki", "Anemo", power=0.9, team={"works_with_reactions": ["Stellar-Swirl"]}
    )
    roster = [
        traveler,
        mizuki,
        DILUC,
        KAEYA,
        XIANGLING,
        BARBARA,
        SUCROSE,
        m("Lisa", "Electro", power=0.6),
        m("Mona", "Hydro", power=0.6),
        m("Collei", "Dendro", power=0.3, heals=False),
        m("Noelle", "Geo", power=0.5, shields=True),
    ]
    found = best_by_reaction(roster, ENABLERS)
    names = [r.shown for r, _ in found]
    assert "Stellar Swirl" in names and "Stellar-Conduct" in names and "Swirl" not in names
    assert [t.score for _, t in found] == sorted((t.score for _, t in found), reverse=True)
    # Each one is the best-scoring team whose headline reaction it is (brute force).
    for r, team in found:
        best = max(
            (score_team(c, ENABLERS) for c in combinations(roster, 4)),
            key=lambda t: t.score if t.label == r.shown else -1,
        )
        assert team.label == r.shown and team.score == best.score, r.shown
    # No converter, no Lunar team.
    assert "Lunar-Charged" not in names


def test_the_main_dps_is_the_main_damage_dealer():
    # Mizuki is stronger, but Diluc is the team's Main DPS: Vaporize runs through him.
    mizuki = m("Yumemizuki Mizuki", "Anemo", power=0.95, heals=True)
    r = score_team((DILUC, mizuki, BARBARA, XIANGLING), {})
    assert r.label == "Vaporize" and not any("doesn't take part" in c for c in r.cons)
    # With no Main DPS, the strongest Sub-DPS carries.
    r = score_team((mizuki, KAEYA, BARBARA, XIANGLING), {})
    assert any("Yumemizuki Mizuki (the main damage dealer)" in c for c in r.cons)


def test_someone_who_can_also_be_main_dps_carries_before_a_sub_dps():
    strong_xiangling = m("Xiangling", "Pyro", power=0.95)
    mizuki = m("Yumemizuki Mizuki", "Anemo", power=0.7, heals=True)
    r = score_team((mizuki, KAEYA, BARBARA, strong_xiangling), {})
    assert not any("(the main damage dealer)" in c for c in r.cons)  # Xiangling carries
    flex = m("Yumemizuki Mizuki", "Anemo", power=0.7, heals=True, also=("dps",))
    r = score_team((flex, KAEYA, BARBARA, strong_xiangling), {})
    assert any("Yumemizuki Mizuki (the main damage dealer)" in c for c in r.cons)
    # A real Main DPS still comes first.
    r = score_team((DILUC, flex, BARBARA, strong_xiangling), {})
    assert r.label == "Vaporize" and not any("(the main damage dealer)" in c for c in r.cons)


def test_elements_that_use_up_the_reaction_lower_it():
    stellar = {"enables": ["Stellar-Conduct", "Stellar-Swirl"]}
    traveler = m("Traveler", "Cryo", also=("dps",), team=stellar)
    mizuki = m("Yumemizuki Mizuki", "Anemo", power=0.85, heals=True, also=("dps",))
    clean = score_team((mizuki, traveler, KAEYA, SUCROSE), {})
    assert clean.label == "Stellar Swirl" and "uses up" not in reasons(clean)
    # Diluc's Pyro melts the Cryo away: Stellar Swirl drops and Melt takes over.
    pyro = score_team((mizuki, traveler, KAEYA, DILUC), {})
    assert pyro.label == "Melt"
    xiangling = score_team((mizuki, traveler, KAEYA, XIANGLING), {})
    assert xiangling.label == "Stellar Swirl"
    assert "Xiangling (Pyro) uses up the elements Stellar Swirl needs." in xiangling.cons


def test_carry_reactions_need_someone_off_field():
    on_field_cryo = m("Ganyu", "Cryo", "dps", power=0.5)
    shield = m("Shield", "Geo", "shielder", shields=True)
    r = score_team((DILUC, on_field_cryo, shield, SUCROSE), {})
    assert r.label == "Melt"
    assert "Nobody applies Cryo from off the field for Diluc." in r.cons
    assert "Nobody applies" not in reasons(score_team((DILUC, KAEYA, shield, SUCROSE), {}))


def test_big_bursts_need_energy():
    hungry = m("Hungry", "Hydro", "healer", heals=True, burst_cost=80)
    alone = score_team((DILUC, KAEYA, hungry, SUCROSE), {})
    assert "Hungry's burst costs 80 Energy, with no battery or Hydro teammate to charge it." in (
        alone.cons
    )
    battery = m("Battery", "Electro", "support", battery=True)
    fed = score_team((DILUC, KAEYA, hungry, battery), {})
    assert not any("Energy" in c for c in fed.cons)
    same = m("Hydro Friend", "Hydro")
    assert not any("Energy" in c for c in score_team((DILUC, KAEYA, hungry, same), {}).cons)


def test_em_sharers_help_reactions_that_run_on_em():
    stellar = {"enables": ["Stellar-Conduct", "Stellar-Swirl"]}
    traveler = m("Traveler", "Cryo", also=("dps",), team=stellar)
    mizuki = m("Yumemizuki Mizuki", "Anemo", power=0.85, heals=True, also=("dps",))
    plain = m("Anemo Friend", "Anemo", "support")
    sharer = m("Sucrose", "Anemo", "support", em_buffer=True)
    without = score_team((mizuki, traveler, KAEYA, plain), {})
    with_em = score_team((mizuki, traveler, KAEYA, sharer), {})
    assert with_em.score > without.score
    assert "Sucrose raises the party's Elemental Mastery, which Stellar Swirl runs on." in (
        with_em.pros
    )
    # Melt also scales on ATK: no EM-sharer bonus there.
    melt = score_team((DILUC, KAEYA, sharer, BARBARA), {})
    assert melt.label != "Stellar Swirl" and "Elemental Mastery" not in reasons(melt)


def test_a_team_does_more_built_around_one_reaction():
    stellar = {"enables": ["Stellar-Conduct", "Stellar-Swirl"]}
    traveler = m("Traveler", "Cryo", also=("dps",), team=stellar)
    mizuki = m("Yumemizuki Mizuki", "Anemo", power=0.85, heals=True, also=("dps",))
    electro = m("Electro Friend", "Electro", "dps", power=0.85)
    # Stellar-Conduct and Stellar Swirl split the same Cryo: Anemo gets in Conduct's way.
    mixed = score_team((traveler, electro, mizuki, KAEYA), {})
    assert mixed.label == "Stellar-Conduct"
    assert "Yumemizuki Mizuki (Anemo) uses up the elements Stellar-Conduct needs." in mixed.cons
    assert "Stellar Swirl is on" not in reasons(mixed)  # no credit for the competing one
    # A competing second reaction adds nothing and says so.
    melt = score_team((DILUC, traveler, mizuki, XIANGLING), {})
    assert melt.label == "Melt"
    assert (
        "Melt and Stellar Swirl compete for the same Cryo: a team built around one does more."
        in melt.cons
    )
    # Helping reactions still count: Swirl spreading, Freeze keeping Cryo for Stellar Swirl.
    vape = score_team((XIANGLING, DILUC, BARBARA, SUCROSE), {})
    assert any(p.startswith("Swirl spreads") for p in vape.pros)
    frozen = score_team((mizuki, traveler, BARBARA, KAEYA), {})
    assert frozen.label == "Stellar Swirl" and "compete" not in reasons(frozen)
    assert "Freeze reactions." in frozen.pros


def test_teams_with_a_needed_role():
    shield = m("Shield", "Geo", "shielder", shields=True, power=0.3, tags=("shielder",))
    buff = m("Buff", "Pyro", "support", power=0.4, tags=("buffer",))
    roster = [DILUC, KAEYA, XIANGLING, SUCROSE, BARBARA, shield, buff]
    for needs, test in (
        (("shielder",), lambda t: "Shield" in t.members),
        (("buffer",), lambda t: "Buff" in t.members),
        (("shielder", "buffer"), lambda t: {"Shield", "Buff"} <= set(t.members)),
    ):
        teams = teams_with_roles(roster, {}, needs, k=2)
        assert teams and all(test(t) for t in teams)
    assert teams_with_roles([DILUC, KAEYA, XIANGLING, SUCROSE], {}, ("shielder",)) == []


def test_teams_built_around_one_reaction():
    stellar = {"enables": ["Stellar-Conduct", "Stellar-Swirl"]}
    traveler = m("Traveler", "Cryo", also=("dps",), team=stellar)
    mizuki = m("Yumemizuki Mizuki", "Anemo", power=0.85, heals=True, also=("dps",))
    electro = m("Electro Friend", "Electro", "dps", power=0.95)
    shield = m("Shield", "Geo", "shielder", shields=True)
    roster = [traveler, mizuki, electro, KAEYA, SUCROSE, BARBARA, DILUC, XIANGLING, shield]
    swirl = focused_teams(roster, {}, "Stellar-Swirl", k=2)
    assert swirl and all(t.label == "Stellar Swirl" for t in swirl)
    assert all(not {"Electro Friend", "Diluc", "Xiangling"} & set(t.members) for t in swirl)
    conduct = focused_teams(roster, {}, "Stellar-Conduct", k=1)
    assert conduct[0].label == "Stellar-Conduct"
    assert not {"Yumemizuki Mizuki", "Sucrose", "Barbara"} & set(conduct[0].members)
    jobs = team_jobs(tuple(m_ for m_ in roster if m_.name in swirl[0].members), "Stellar-Swirl")
    assert "Turns on Stellar Swirl" in jobs["Traveler"]
    assert "Swirls the Cryo" in jobs["Yumemizuki Mizuki"]
