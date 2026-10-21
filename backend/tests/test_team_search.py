"""The fast team search returns exactly what scoring every team used to return."""

import random
from dataclasses import replace

import pytest
import team_reference as ref

from app.recommend import teams
from app.recommend.endgame import abyss_plan, disjoint_teams, parse_focus
from app.recommend.teams import Member, best_teams, score_team

ELEMENTS = ["Pyro", "Hydro", "Cryo", "Electro", "Dendro", "Anemo", "Geo"]
ROLES = ["dps", "sub_dps", "support", "healer", "shielder"]
SPECIAL = ["Lunar-Charged", "Lunar-Bloom", "Lunar-Crystallize", "Stellar-Swirl", "Stellar-Conduct"]
ENABLERS = {"Lunar-Charged": ["Ineffa", "Flins"], "Stellar-Swirl": ["Vesna"]}


def _rule(rng: random.Random, nested: bool = False) -> dict:
    kinds = ["needs_swirl_partner", "needs_healer", "only_elements", "needs_elements"]
    kind = rng.choice([*kinds, "element_count", *([] if nested else ["any"])])
    rule: dict = {"kind": kind}
    if rng.random() < 0.6:
        rule["reason"] = f"{kind} reason {rng.randint(0, 2)}"
    if kind in ("only_elements", "needs_elements"):
        rule["elements"] = rng.sample(ELEMENTS, rng.randint(1, 3))
        rule["at_least"] = rng.randint(1, 2)
    elif kind == "element_count":
        rule["element"], rule["at_least"] = rng.choice(ELEMENTS), rng.randint(2, 3)
    elif kind == "any":
        rule["rules"] = [_rule(rng, nested=True) for _ in range(rng.randint(1, 2))]
    return rule


def _member(rng: random.Random, name: str, plain: float) -> Member:
    team: dict = {}
    rules: tuple = ()
    if rng.random() > plain:
        for key, size in (("enables", 2), ("wants_reactions", 1), ("works_with_reactions", 1)):
            if rng.random() < 0.3:
                team[key] = rng.sample(SPECIAL, rng.randint(1, size))
        for flag in ("moonsign", "ascendant_gleam", "nightsoul", "wants_hexerei", "hexerei_member"):
            if rng.random() < 0.2:
                team[flag] = True
        if rng.random() < 0.3:
            rules = tuple(_rule(rng) for _ in range(rng.randint(1, 2)))
    return Member(
        name=name,
        element=rng.choice(ELEMENTS),
        role=rng.choice(ROLES),
        power=rng.choice([0.0, 0.8, round(rng.random(), 3), round(rng.uniform(0.5, 1), 3)]),
        heals=rng.random() < 0.15,
        shields=rng.random() < 0.1,
        rarity=rng.choice([4, 5]),
        support=rng.randint(0, 10),
        team=team,
        rules=rules,
        owned=rng.random() < 0.9,
        level=rng.choice([0, 20, 39, 40, 60, 80, 90]),
        constellation=rng.randint(0, 6),
        also=("dps",) if rng.random() < 0.2 else (),
        burst_cost=rng.choice([0, 40, 60, 80, 90]),
        battery=rng.random() < 0.15,
        off_field=rng.random() < 0.4,
        em_buffer=rng.random() < 0.15,
    )


def _roster(rng: random.Random, n: int) -> list[Member]:
    plain = rng.random()
    return [_member(rng, f"C{i}", plain) for i in range(n)]


def _view(results):
    return [(r.members, r.score, r.label, r.pros, r.cons) for r in results]


@pytest.fixture(autouse=True)
def _fresh_memo():
    teams._MEMO.clear()
    yield
    teams._MEMO.clear()


def test_scores_and_reasons_match_the_reference():
    rng = random.Random(11)
    for _ in range(1500):
        team = tuple(_member(rng, f"C{i}", rng.random()) for i in range(4))
        assert _view([score_team(team, ENABLERS)]) == _view([ref.score_team(team, ENABLERS)])


@pytest.mark.parametrize("seed", range(4))
def test_best_teams_match_scoring_every_team(seed):
    rng = random.Random(seed)
    for _ in range(40):
        roster = _roster(rng, rng.choice([4, 6, 13, 15, 18, 22]))
        must = tuple(_member(rng, f"M{j}", 0.5) for j in range(rng.choice([0, 0, 1, 2, 3])))
        if must and rng.random() < 0.3:
            must = (roster[0], *must[1:])  # someone from the roster, as /teams/custom does
        k = rng.choice([0, 1, 2, 3, 5, 8])
        limit = rng.choice([14, 16, len(roster)])
        teams._MEMO.clear()
        got = best_teams(roster, ENABLERS, k=k, must=must, pool_limit=limit)
        assert _view(got) == _view(
            ref.best_teams(roster, ENABLERS, k=k, must=must, pool_limit=limit)
        )


def test_large_strong_roster_is_fast_and_exact():
    # 28 characters, all strong: C(28, 4) = 20,475 teams. The reference scores them all;
    # the search needs a tiny fraction.
    rng = random.Random(5)
    roster = [replace(m, power=round(rng.uniform(0.8, 1.0), 3)) for m in _roster(rng, 28)]
    pool = teams._facts(teams.candidate_pool(roster, 28))
    search = teams._Search(pool, (), 4)
    picks = teams._varied(search, 3)
    assert search.scored < 2_000
    got = [teams.score_team(tuple(pool[i].member for i in t), ENABLERS) for t in picks]
    assert _view(got) == _view(ref.best_teams(roster, ENABLERS, k=3, pool_limit=28))
    for k in (1, 5):
        assert _view(best_teams(roster, ENABLERS, k=k, pool_limit=28)) == _view(
            ref.best_teams(roster, ENABLERS, k=k, pool_limit=28)
        )


def test_a_wrong_first_guess_only_costs_time(monkeypatch):
    # The search starts from a guessed score for the k-th team; when the guess is too high
    # it lowers the floor step by step, picking up where it left off.
    monkeypatch.setattr(teams, "_guess_floor", lambda search, goal: 100)
    rng = random.Random(21)
    for _ in range(12):
        roster = _roster(rng, rng.choice([16, 20]))
        must = tuple(_member(rng, "M0", 0.5) for _ in range(rng.choice([0, 1])))
        k = rng.choice([2, 3, 5, 8])
        teams._MEMO.clear()
        assert _view(best_teams(roster, ENABLERS, k=k, must=must, pool_limit=20)) == _view(
            ref.best_teams(roster, ENABLERS, k=k, must=must, pool_limit=20)
        )


def test_the_first_guess_never_searches_itself(monkeypatch):
    # The guess scores every team of the strongest few; even a big "few" must not recurse.
    monkeypatch.setattr(teams, "PREFIX", 20)
    roster = _roster(random.Random(4), 22)
    assert _view(best_teams(roster, ENABLERS, k=3, pool_limit=22)) == _view(
        ref.best_teams(roster, ENABLERS, k=3, pool_limit=22)
    )


def test_a_member_passed_twice_is_scored_as_before():
    rng = random.Random(3)
    roster = _roster(rng, 16)
    twice = roster[2]
    assert _view(best_teams(roster, ENABLERS, k=1, must=(twice, twice))) == _view(
        ref.best_teams(roster, ENABLERS, k=1, must=(twice, twice))
    )


def test_repeat_searches_come_from_the_memo_and_can_be_changed_safely():
    rng = random.Random(8)
    roster = _roster(rng, 16)
    first = best_teams(roster, ENABLERS, k=5)
    first[0].pros.append("changed by a caller")
    again = best_teams(roster, ENABLERS, k=5)
    assert "changed by a caller" not in again[0].pros
    assert _view(again) == _view(ref.best_teams(roster, ENABLERS, k=5))
    # A shorter answer is the start of a longer one.
    assert _view(best_teams(roster, ENABLERS, k=3)) == _view(again[:3])
    assert len(teams._MEMO) == 1


def test_memo_misses_when_anything_scoring_reads_changes():
    rng = random.Random(9)
    roster = [replace(m, team={}, rules=()) for m in _roster(rng, 15)]
    before = best_teams(roster, ENABLERS, k=3)
    star = before[0].members[0]

    # A new sync: one character got stronger.
    stronger = [replace(m, power=1.0) if m.name == star else m for m in roster]
    assert _view(best_teams(stronger, ENABLERS, k=3)) == _view(
        ref.best_teams(stronger, ENABLERS, k=3)
    )
    # A game-data update: same Member fields, but the kit now turns on a reaction. Member
    # equality ignores `team`, so the memo key must not.
    kit = {"enables": ["Lunar-Charged"], "moonsign": True}
    updated = [replace(m, team=kit) if m.name == star else m for m in roster]
    assert updated == roster
    assert _view(best_teams(updated, ENABLERS, k=3)) == _view(
        ref.best_teams(updated, ENABLERS, k=3)
    )
    # Explanations name enablers from the catalog, so they're part of the key too.
    wants = [replace(m, team={"wants_reactions": ["Lunar-Charged"]}) for m in roster]
    other = {"Lunar-Charged": ["Someone Else"]}
    assert _view(best_teams(wants, ENABLERS, k=1)) == _view(ref.best_teams(wants, ENABLERS, k=1))
    assert _view(best_teams(wants, other, k=1)) == _view(ref.best_teams(wants, other, k=1))


def test_memo_is_bounded():
    rng = random.Random(10)
    roster = _roster(rng, 6)
    for i in range(teams.MEMO_SIZE + 20):
        best_teams([replace(m, level=i) for m in roster], ENABLERS, k=1)
    assert len(teams._MEMO) == teams.MEMO_SIZE


def _half(h):
    return None if h is None else (_view([h.team]), h.fit.bonus, h.fit.reasons)


@pytest.mark.parametrize("seed", range(3))
def test_abyss_and_theater_plans_match_the_reference(seed):
    rng = random.Random(100 + seed)
    disorders = [
        "Characters' Swirl DMG increased by 200% and Stellar Swirl DMG increased by 75%.",
        "Characters' Electro-Charged DMG increased by 200%.",
        "All party members gain a 75% Cryo DMG Bonus.",
        "Characters' Normal Attack Pyro DMG increased by 75%.",
        "Bloom and Lunar-Bloom DMG increased; Hydro DMG +50%.",
    ]
    for _ in range(12):
        roster = _roster(rng, rng.choice([3, 6, 9, 14, 20]))
        first = parse_focus(rng.sample(disorders, rng.randint(0, 2)))
        second = parse_focus(rng.sample(disorders, rng.randint(0, 2)))
        shortlist = rng.choice([5, 250])
        got = abyss_plan(roster, ENABLERS, first, second, shortlist=shortlist)
        want = ref.abyss_plan(roster, ENABLERS, first, second, shortlist=shortlist)
        assert (_half(got.first), _half(got.second), got.note) == (
            _half(want.first),
            _half(want.second),
            want.note,
        )
        count = rng.choice([1, 3])
        assert _view(disjoint_teams(roster, ENABLERS, count)) == _view(
            ref.disjoint_teams(roster, ENABLERS, count)
        )
