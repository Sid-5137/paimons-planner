import numpy as np
import pytest

from app.pity.config import DEFAULT_RULES, Track
from app.pity.model import effective_fifty_fifty_rate, expected_pulls, hit_probs, pulls_pmf
from app.pity.planner import (
    Budget,
    CharacterStart,
    Goal,
    TargetedStart,
    character_curve,
    plan_goals,
    pull_then_save,
    sequential,
    targeted_curve,
)
from app.pity.stats import binomial_luck, pity_luck

CHAR = DEFAULT_RULES.tracks[Track.CHARACTER]
WEAPON = DEFAULT_RULES.tracks[Track.WEAPON]


@pytest.mark.parametrize("curve", [CHAR.five, WEAPON.five, CHAR.four, WEAPON.four])
def test_distribution_sums_to_one_and_hits_hard_pity(curve):
    assert hit_probs(curve)[-1] == 1.0
    assert pulls_pmf(curve).sum() == pytest.approx(1.0)
    assert pulls_pmf(curve, start_pity=curve.hard - 1)[1] == 1.0


def test_expected_pulls_match_consolidated_rates():
    # Community consolidated rates: ~1.6% (character) and ~1.85% (weapon).
    assert expected_pulls(CHAR.five) == pytest.approx(62.30, abs=0.01)
    assert expected_pulls(WEAPON.five) == pytest.approx(53.25, abs=0.01)


def test_radiance_consolidated_rate_is_about_55_percent():
    # Official: 55% consolidated featured rate on a 50/50. The community counter model
    # gives ~54.5%; the tiny base trigger chance accounts for the rest.
    rate = effective_fifty_fifty_rate(DEFAULT_RULES.radiance)
    assert rate == pytest.approx(0.55, abs=0.006)


def test_character_curve_bounds():
    one = character_curve(1)
    assert one.within(0) == 0.0
    assert one.within(180) == pytest.approx(1.0)
    assert one.within(89) < 1.0
    assert np.all(np.diff(one.cdf) >= -1e-12)
    guaranteed = character_curve(1, CharacterStart(guaranteed=True))
    assert guaranteed.within(90) == pytest.approx(1.0)
    assert character_curve(1, CharacterStart(pity=89, guaranteed=True)).within(1) == 1.0


def test_weapon_curve_bounds():
    assert targeted_curve(Track.WEAPON, 1).within(160) == pytest.approx(1.0)
    banked = targeted_curve(Track.WEAPON, 1, TargetedStart(fate_points=1))
    assert banked.within(80) == pytest.approx(1.0)


def test_sequential_is_harder_than_either_goal():
    a, b = character_curve(1), targeted_curve(Track.WEAPON, 1)
    both = sequential(a, b)
    for n in (50, 100, 200, 300):
        assert both.within(n) <= min(a.within(n), b.within(n)) + 1e-12
    assert both.within(340) == pytest.approx(1.0)


def _simulate_character(copies: int, trials: int, seed: int) -> np.ndarray:
    """Vectorized Monte Carlo of the character banner; returns pulls used per trial."""
    rng = np.random.default_rng(seed)
    rad = DEFAULT_RULES.radiance
    probs = hit_probs(CHAR.five)
    trigger = np.array([rad.trigger_chance(c) for c in range(rad.max_counter + 1)])
    pity = np.zeros(trials, dtype=int)
    guaranteed = np.zeros(trials, dtype=bool)
    counter = np.zeros(trials, dtype=int)
    got = np.zeros(trials, dtype=int)
    used = np.zeros(trials, dtype=int)
    for _ in range(copies * 180):
        active = got < copies
        if not active.any():
            break
        used[active] += 1
        hit = active & (rng.random(trials) < probs[pity])
        pity = np.where(hit, 0, np.where(active, pity + 1, pity))
        fifty = hit & ~guaranteed
        radiance = fifty & (rng.random(trials) < trigger[counter])
        natural_win = fifty & ~radiance & (rng.random(trials) < rad.base_win)
        lost = fifty & ~radiance & ~natural_win
        counter = np.where(radiance, rad.reset_to, counter)
        counter = np.where(natural_win, np.maximum(counter - 1, 0), counter)
        counter = np.where(lost, np.minimum(counter + 1, rad.max_counter), counter)
        featured = hit & ~lost
        guaranteed = np.where(featured, False, np.where(lost, True, guaranteed))
        got += featured
    return used


def test_dp_matches_monte_carlo():
    copies = 2
    used = _simulate_character(copies, trials=200_000, seed=7)
    curve = character_curve(copies)
    for n in (100, 150, 200, 250):
        assert curve.within(n) == pytest.approx((used <= n).mean(), abs=0.006)
    assert curve.expected == pytest.approx(used.mean(), rel=0.01)


def _simulate_featured_times(trials: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Monte Carlo: the pull on which the first and second featured 5★ arrive."""
    rng = np.random.default_rng(seed)
    rad = DEFAULT_RULES.radiance
    probs = hit_probs(CHAR.five)
    trigger = np.array([rad.trigger_chance(c) for c in range(rad.max_counter + 1)])
    pity = np.zeros(trials, dtype=int)
    guaranteed = np.zeros(trials, dtype=bool)
    counter = np.zeros(trials, dtype=int)
    got = np.zeros(trials, dtype=int)
    times = np.zeros((2, trials), dtype=int)
    for t in range(1, 361):
        active = got < 2
        hit = active & (rng.random(trials) < probs[pity])
        pity = np.where(hit, 0, np.where(active, pity + 1, pity))
        fifty = hit & ~guaranteed
        radiance = fifty & (rng.random(trials) < trigger[counter])
        natural_win = fifty & ~radiance & (rng.random(trials) < rad.base_win)
        lost = fifty & ~radiance & ~natural_win
        counter = np.where(radiance, rad.reset_to, counter)
        counter = np.where(natural_win, np.maximum(counter - 1, 0), counter)
        counter = np.where(lost, np.minimum(counter + 1, rad.max_counter), counter)
        featured = hit & ~lost
        guaranteed = np.where(featured, False, np.where(lost, True, guaranteed))
        for k in (0, 1):
            times[k] = np.where(featured & (got == k), t, times[k])
        got += featured
    return times[0], times[1]


def test_pull_then_save_edges():
    start = CharacterStart(pity=40)
    one, two = character_curve(1, start), character_curve(2, start)
    # Pulling nothing now leaves the later odds exactly as if saving everything.
    skip = pull_then_save(0, 200, start)
    assert skip.now == 0.0 and skip.both == 0.0
    assert skip.later == pytest.approx(one.within(200))
    for now, later in ((30, 120), (80, 200), (150, 150)):
        plan = pull_then_save(now, later, start)
        assert plan.now == pytest.approx(one.within(now))
        assert plan.both <= plan.now + 1e-12
        assert plan.later <= one.within(later) + 1e-12  # pulling now never helps later
    # With both deadlines the same, getting both is just two featured copies.
    assert pull_then_save(150, 150, start).both == pytest.approx(two.within(150))


def test_pull_then_save_matches_monte_carlo():
    t1, t2 = _simulate_featured_times(trials=200_000, seed=11)
    for now, later in ((60, 140), (90, 120), (40, 220)):
        plan = pull_then_save(now, later)
        got_now = t1 <= now
        both = got_now & (t2 <= later)
        later_only = ~got_now & (t1 <= later)
        assert plan.now == pytest.approx(got_now.mean(), abs=0.006)
        assert plan.both == pytest.approx(both.mean(), abs=0.006)
        assert plan.later == pytest.approx((both | later_only).mean(), abs=0.006)


def test_plan_goals_matches_the_single_goal_planners():
    start = CharacterStart(pity=30, guaranteed=False, radiance=1)
    weapon = TargetedStart(pity=21, guaranteed=True)
    char = Goal("character", 0)

    def at(goal, pulls):
        return Goal(goal.kind, pulls)

    # One character goal is the character curve.
    assert plan_goals([at(char, 120)], start)[-1] == pytest.approx(
        character_curve(1, start).within(120)
    )
    # Two featured characters by the same date are two copies.
    assert plan_goals([at(char, 200), at(char, 200)], start)[-1] == pytest.approx(
        character_curve(2, start).within(200)
    )
    # A character then a weapon by the same date is the planner's character + weapon goal.
    both = sequential(character_curve(1, start), targeted_curve(Track.WEAPON, 1, weapon))
    ladder = plan_goals([at(char, 220), Goal("weapon", 220)], start, weapon)
    assert ladder[-1] == pytest.approx(both.within(220))
    # Two dates: the same as pulling now, then saving.
    assert plan_goals([at(char, 70), at(char, 190)], start)[-1] == pytest.approx(
        pull_then_save(70, 190, start).both
    )


def _simulate_both_weapons(trials: int, seed: int, pity: int, guaranteed: bool) -> np.ndarray:
    """Monte Carlo: pulls until both weapons of one banner are in hand, charting A first, then
    B. A 5★ that isn't the charted one gives a fate point, and the next one is."""
    rng = np.random.default_rng(seed)
    probs = hit_probs(WEAPON.five)
    used = np.zeros(trials, dtype=int)
    for i in range(trials):
        p, g, fate, got, want = pity, guaranteed, 0, set(), "A"
        while len(got) < 2:
            used[i] += 1
            if rng.random() >= probs[p]:
                p += 1
                continue
            p = 0
            if fate:
                hit, g, fate = want, False, 0
            elif g or rng.random() < WEAPON.featured_five_chance:
                hit, g = ("A", "B")[int(rng.random() < 0.5)], False
                fate = 0 if hit == want else 1
            else:
                hit, g, fate = "standard", True, 1
            got.add(hit) if hit != "standard" else None
            if want in got:
                want, fate = "B", 0
    return used


@pytest.mark.parametrize("guaranteed", [False, True])
def test_both_weapons_of_one_banner_match_monte_carlo(guaranteed):
    """Missing the one you charted often means getting the other, which you wanted anyway."""
    start = TargetedStart(pity=21, guaranteed=guaranteed)
    used = _simulate_both_weapons(20_000, 5, 21, guaranteed)
    for n in (90, 130, 180):
        ladder = plan_goals([Goal("weapon", n, "x"), Goal("weapon", n, "x")], weapon_start=start)
        assert ladder[-1] == pytest.approx((used <= n).mean(), abs=0.012)
        # The first is no different from charting it alone.
        assert ladder[0] == pytest.approx(targeted_curve(Track.WEAPON, 1, start).within(n))
    # On two banners (two dates) there's no such luck.
    apart = plan_goals([Goal("weapon", 130, "x"), Goal("weapon", 130, "y")], weapon_start=start)
    assert apart[-1] < (used <= 130).mean() - 0.02


def test_plan_goals_ladder_only_goes_down():
    goals = [Goal("character", 80), Goal("weapon", 80), Goal("character", 260)]
    goals.append(Goal("weapon", 300))
    ladder = plan_goals(goals, CharacterStart(pity=56))
    assert all(a >= b - 1e-12 for a, b in zip(ladder, ladder[1:], strict=False))
    assert 0 < ladder[-1] < ladder[0] <= 1
    assert plan_goals([Goal("character", 0)])[-1] == 0.0


def test_budget_pulls():
    budget = Budget(primogems=1600, fates=5, starglitter=12, daily_primogems=150, days=10)
    assert budget.pulls() == 5 + (1600 + 1500) // 160 + 2


def test_luck_percentiles():
    assert pity_luck([10], CHAR.five) == pytest.approx(0.994**10, abs=0.01)  # P(needing more)
    assert pity_luck([90], CHAR.five) < 0.1
    assert pity_luck([62, 63, 61], CHAR.five) == pytest.approx(0.5, abs=0.2)
    assert binomial_luck(5, 5, 0.5) > 0.9
    assert binomial_luck(0, 5, 0.5) < 0.1
