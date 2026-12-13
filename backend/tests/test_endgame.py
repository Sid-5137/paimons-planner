from app.recommend.endgame import (
    Focus,
    abyss_plan,
    disjoint_teams,
    fit,
    parse_focus,
    second_team_options,
    theater_plan,
)
from app.recommend.teams import Member

DIFFICULTIES = [
    {"name": "Easy", "acts": 3, "characters": 8, "min_level": 60},
    {"name": "Hard", "acts": 8, "characters": 16, "min_level": 70},
]


def m(name, element, role="sub_dps", power=0.8, level=80, owned=True, **extra):
    return Member(
        name=name, element=element, role=role, power=power, level=level, owned=owned, **extra
    )


ROSTER = [
    m("Diluc", "Pyro", "dps"),
    m("Xiangling", "Pyro"),
    m("Bennett", "Pyro", "healer", heals=True),
    m("Kaeya", "Cryo"),
    m("Barbara", "Hydro", "healer", heals=True),
    m("Mona", "Hydro"),
    m("Sucrose", "Anemo", "support"),
    m("Lisa", "Electro"),
    m("Fischl", "Electro"),
    m("Noelle", "Geo", "dps", shields=True),
]


def test_disorder_text_becomes_reactions_and_elements():
    swirl = parse_focus(
        ["Characters' Swirl DMG increased by 200% and Stellar Swirl DMG increased by 75%."]
    )
    assert swirl.reactions == ("Swirl", "Stellar-Swirl") and swirl.elements == ()
    ec = parse_focus(["Characters' Electro-Charged DMG increased by 200%."])
    assert ec.reactions == ("Electro-Charged",) and ec.elements == ()  # not the element Electro
    cryo = parse_focus(["All party members gain a 75% Cryo DMG Bonus."])
    assert cryo.elements == ("Cryo",)
    assert parse_focus(["Characters' Normal Attack Pyro DMG increased by 75%."]).elements == (
        "Pyro",
    )
    assert parse_focus(["Some new reaction nobody knows."]) == Focus(
        text=("Some new reaction nobody knows.",)
    )


def test_fit_rewards_the_boosted_reaction_and_element():
    by = {x.name: x for x in ROSTER}
    team = (by["Sucrose"], by["Kaeya"], by["Barbara"], by["Diluc"])
    assert fit(team, parse_focus(["Swirl DMG increased."])).bonus > 0
    geo_only = (by["Noelle"], m("Zhongli", "Geo"), m("Albedo", "Geo"), m("Gorou", "Geo"))
    assert fit(geo_only, parse_focus(["Swirl DMG increased."])).bonus == 0
    two_pyro = fit(
        (by["Diluc"], by["Xiangling"], by["Kaeya"], by["Barbara"]), Focus(elements=("Pyro",))
    )
    assert two_pyro.bonus == 6 and "2 Pyro characters" in two_pyro.reasons[0]


def test_abyss_plan_uses_two_separate_teams_that_fit_their_half():
    first = parse_focus(["Characters' Swirl DMG increased by 200%."])
    second = parse_focus(["Characters' Electro-Charged DMG increased by 200%."])
    plan = abyss_plan(ROSTER, {}, first, second)
    a, b = plan.first.team.members, plan.second.team.members
    assert not set(a) & set(b)
    assert "Sucrose" in a and plan.first.fit.bonus > 0
    elements = {x.name: x.element for x in ROSTER}
    assert {"Electro", "Hydro"} <= {elements[n] for n in b}


def test_abyss_plan_explains_a_small_roster():
    plan = abyss_plan(ROSTER[:5], {}, Focus(), Focus())
    assert plan.first is not None and plan.second is None
    assert "needs 8" in plan.note


def test_team_two_options_never_use_team_one_or_unbuilt_characters():
    roster = [*ROSTER, m("Amber", "Pyro", power=0)]
    taken = {"Diluc", "Xiangling", "Bennett", "Sucrose"}
    options = second_team_options(roster, {}, taken, Focus())
    assert len(options) == 3
    for o in options:
        assert not set(o.team.members) & (taken | {"Amber"})
    values = [o.value for o in options]
    assert values == sorted(values, reverse=True)
    for i, a in enumerate(options):
        for b in options[:i]:
            assert len(set(a.team.members) & set(b.team.members)) <= 2


def test_team_two_options_follow_the_half():
    second = parse_focus(["Characters' Electro-Charged DMG increased by 200%."])
    taken = {"Diluc", "Xiangling", "Bennett", "Noelle"}
    best = second_team_options(ROSTER, {}, taken, second)[0]
    elements = {x.name: x.element for x in ROSTER}
    assert {"Electro", "Hydro"} <= {elements[n] for n in best.team.members}
    assert best.fit.bonus > 0


def test_team_two_options_need_four_built_characters():
    taken = {"Diluc", "Xiangling", "Bennett", "Kaeya"}
    assert second_team_options(ROSTER[:7], {}, taken, Focus()) == []


def test_theater_counts_trials_owned_guests_and_levels():
    season = {
        "elements": ["Hydro", "Cryo", "Anemo"],
        "special_guests": ["Fischl", "Yae Miko"],
        "opening": ["Kaeya", "Neuvillette"],
    }
    owned = [
        *ROSTER,
        m("Chongyun", "Cryo", level=50),
        m("Layla", "Cryo", level=65),
        m("Collei", "Dendro", level=90),  # wrong element: never counts
    ]
    trials = {
        "Kaeya": m("Kaeya", "Cryo", owned=False, level=0),
        "Neuvillette": m("Neuvillette", "Hydro", "dps", owned=False, level=0),
    }
    plan = theater_plan(owned, season, DIFFICULTIES, trials, {})
    easy, hard = plan.difficulties
    # Barbara, Mona, Sucrose, Layla + guest Fischl + opening Kaeya (yours) and Neuvillette (trial)
    assert easy.have == 7 and not easy.ok
    assert [x["name"] for x in easy.level_up] == ["Chongyun"]
    assert hard.have == 6  # Layla (65) drops out below 70
    assert plan.missing_guests == ["Yae Miko"]
    cast = {x.name: x for x in plan.cast}
    assert cast["Kaeya"].owned and not cast["Neuvillette"].owned
    assert "Collei" not in cast and "Chongyun" not in cast


def test_disjoint_teams_share_nobody():
    teams = disjoint_teams(ROSTER, {}, 3)
    assert len(teams) == 2  # ten characters make two full teams
    assert not set(teams[0].members) & set(teams[1].members)


def test_an_abyss_period_dated_a_month_late_is_put_right():
    from app.gamedata.generate import _close_abyss_gaps

    def period(id, start, end):
        return {"id": id, "start": f"{start} 04:00:00", "end": f"{end} 03:59:59"}

    periods = [
        period(126, "2027-01-16", "2027-02-16"),  # really December's
        period(125, "2026-11-16", "2026-12-16"),
        period(124, "2026-10-16", "2026-11-16"),
    ]
    _close_abyss_gaps(periods)
    assert [(p["id"], p["start"], p["end"]) for p in periods] == [
        (124, "2026-10-16 04:00:00", "2026-11-16 03:59:59"),
        (125, "2026-11-16 04:00:00", "2026-12-16 03:59:59"),
        (126, "2026-12-16 04:00:00", "2027-01-16 03:59:59"),
    ]
    # A real hole (a number is missing) is left alone: we don't know what was in it.
    hole = [period(125, "2026-11-16", "2026-12-16"), period(127, "2027-01-16", "2027-02-16")]
    _close_abyss_gaps(hole)
    assert hole[1]["start"] == "2027-01-16 04:00:00"
