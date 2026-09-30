from app.recommend.teams import Member, best_teams, score_team, what_if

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
    vesna = m("Vesna", "Anemo", team={"enables": ["Stellar-Swirl"]})
    vodyanitsa = m(
        "Vodyanitsa", "Hydro", "healer", heals=True, team={"wants_reactions": ["Stellar-Swirl"]}
    )
    without = score_team((vodyanitsa, DILUC, XIANGLING, SUCROSE), ENABLERS)
    assert any("needs Stellar-Swirl" in c and "Vesna" in c for c in without.cons)
    with_it = score_team((vodyanitsa, vesna, KAEYA, DILUC), ENABLERS)
    assert with_it.label == "Stellar-Swirl"
    assert any("Stellar-Swirl is on (Vesna)" in p for p in with_it.pros)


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
