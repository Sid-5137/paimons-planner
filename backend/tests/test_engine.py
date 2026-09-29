import random
from datetime import datetime, timedelta

from helpers import FakeGame, Seq
from hypothesis import given
from hypothesis import strategies as st

from app.pity.config import Track
from app.pity.engine import (
    Banner,
    EngineInputs,
    Outcome,
    TrackOverride,
    Tri,
    compute_states,
    dedupe_sorted,
    history_looks_complete,
)

GAME = FakeGame()
COMPLETE = EngineInputs(overrides={Track.CHARACTER: TrackOverride(history_complete=True)})


def character(seq: Seq, inputs: EngineInputs = COMPLETE, game: FakeGame = GAME):
    return compute_states(seq.wishes, game, inputs)[Track.CHARACTER]


def test_lost_fifty_fifty_at_78_then_guaranteed():
    seq = Seq().threes(77).five("Diluc")
    state = character(seq)
    hit = state.five_stars[0]
    assert (hit.pity, hit.outcome) == (78, Outcome.LOST)
    assert state.pity5 == 0 and state.pity5_exact
    assert state.guarantee is Tri.YES

    seq.threes(30).five("Furina")
    state = character(seq)
    assert state.five_stars[1].outcome is Outcome.GUARANTEED
    assert state.five_stars[1].pity == 31
    assert state.guarantee is Tri.NO


def test_won_fifty_fifty():
    state = character(Seq().threes(10).five("Furina"))
    assert state.five_stars[0].outcome is Outcome.WON
    assert state.guarantee is Tri.NO


def test_history_starting_mid_pity_is_unknown_until_a_five_star():
    seq = Seq().threes(40)
    state = character(seq, EngineInputs())
    assert state.pity5 == 40 and not state.pity5_exact
    assert state.guarantee is Tri.UNKNOWN

    seq.five("Furina").threes(12).five("Diluc")
    state = character(seq, EngineInputs())
    first, second = state.five_stars
    assert first.pity is None
    assert first.outcome is Outcome.FEATURED  # won or guaranteed: can't tell
    assert (second.pity, second.outcome) == (13, Outcome.LOST)
    assert state.guarantee is Tri.YES


def test_unknown_guarantee_resolves_on_a_standard_five_star():
    state = character(Seq().threes(5).five("Qiqi"), EngineInputs())
    assert state.five_stars[0].outcome is Outcome.LOST
    assert state.guarantee is Tri.YES


def test_user_override_sets_starting_guarantee():
    inputs = EngineInputs(overrides={Track.CHARACTER: TrackOverride(guarantee=Tri.YES)})
    state = character(Seq().threes(5).five("Furina"), inputs)
    assert state.five_stars[0].outcome is Outcome.GUARANTEED


def test_four_star_slips_one_pull_when_five_star_takes_its_slot():
    # 4★, then 9 misses, then a 5★ on the pull where the 4★ was due, then the 4★.
    seq = Seq().four().threes(9).five("Furina").four("Xingqiu")
    state = character(seq)
    four_rows = [r for r in state.rows if r.wish.rank == 4]
    assert four_rows[1].pity == 11
    assert state.anomalies == []
    assert state.pity4 == 0


def test_nine_pulls_without_four_star_leaves_pity4_at_nine():
    state = character(Seq().four().threes(9))
    assert state.pity4 == 9 and state.pity4_exact


def test_ten_pull_with_identical_timestamps_is_ordered_by_id():
    seq = Seq().threes(50)
    ten_pull_time = datetime(2026, 2, 1, 12, 0)
    seq.at(ten_pull_time).threes(5).five("Furina").threes(4)
    for i in range(-10, 0):
        w = seq.wishes[i]
        seq.wishes[i] = type(w)(**{**w.__dict__, "time": ten_pull_time})
    shuffled = seq.wishes[:]
    random.Random(1).shuffle(shuffled)
    state = compute_states(shuffled, GAME, COMPLETE)[Track.CHARACTER]
    assert state.five_stars[0].pity == 56
    assert state.pity5 == 4


def test_301_and_400_share_one_track():
    seq = Seq().threes(30, gacha_type="301").threes(30, gacha_type="400")
    seq.five("Furina", gacha_type="400")
    states = compute_states(seq.wishes, GAME, COMPLETE)
    assert set(states) == {Track.CHARACTER}
    assert states[Track.CHARACTER].five_stars[0].pity == 61


def test_standard_pool_membership_depends_on_pull_date():
    joined = datetime(2026, 6, 1)
    game = FakeGame(joined={"Tighnari": joined})
    before = character(Seq(start=datetime(2026, 3, 1)).threes(3).five("Tighnari"), game=game)
    after = character(Seq(start=datetime(2026, 7, 1)).threes(3).five("Tighnari"), game=game)
    assert before.five_stars[0].outcome is Outcome.WON
    assert after.five_stars[0].outcome is Outcome.LOST


def test_pity_above_hard_pity_is_flagged():
    state = character(Seq().threes(95).five("Furina"))
    assert any("above hard pity" in a for a in state.anomalies)


def test_radiance_counter_moves_on_fifty_fifty_results_only():
    seq = Seq(start=datetime(2025, 1, 1)).threes(3).five("Diluc")  # lost: counter +1
    assert character(seq).radiance_value == 1
    seq.threes(3).five("Furina")  # guaranteed: unchanged
    assert character(seq).radiance_value == 1
    seq.threes(3).five("Diluc")  # lost again
    assert character(seq).radiance_value == 2
    seq.threes(3).five("Furina").threes(3).five("Furina")  # guaranteed, then a natural win
    assert character(seq).radiance_value == 1


def test_radiance_win_at_three_resets_to_one():
    seq = Seq(start=datetime(2025, 1, 1))
    for _ in range(3):
        seq.threes(2).five("Diluc").threes(2).five("Furina")  # lose, then guaranteed
    assert character(seq).radiance_value == 3
    seq.threes(2).five("Furina")  # 50/50 at counter 3: Radiance
    state = character(seq)
    assert state.five_stars[-1].outcome is Outcome.WON
    assert state.radiance_value == 1


def test_unknown_radiance_counter_narrows_with_losses():
    seq = Seq(start=datetime(2025, 1, 1)).threes(2).five("Qiqi").threes(2).five("Furina")
    state = character(seq, EngineInputs())
    assert state.radiance == {1, 2, 3}  # a loss at 3 was impossible
    seq.threes(2).five("Diluc").threes(2).five("Furina")
    seq.threes(2).five("Mona").threes(2).five("Furina")
    assert character(seq, EngineInputs()).radiance_value == 3


# --- Weapon banner ------------------------------------------------------------------------

BANNER_A = Banner(
    id="w-a",
    gacha_type="302",
    start=datetime(2026, 1, 1),
    end=datetime(2026, 1, 20, 23, 59),
    featured5=("Splendor of Tranquil Waters", "Mistsplitter Reforged"),
)
BANNER_B = Banner(
    id="w-b",
    gacha_type="302",
    start=datetime(2026, 1, 21),
    end=datetime(2026, 2, 10, 23, 59),
    featured5=("Absolution", "Staff of Homa"),
)
WEAPON_GAME = FakeGame(banners=(BANNER_A, BANNER_B))


def weapon(seq: Seq, targets: dict[str, str], complete: bool = True):
    inputs = EngineInputs(
        targets=targets,
        overrides={Track.WEAPON: TrackOverride(history_complete=complete)},
    )
    return compute_states(seq.wishes, WEAPON_GAME, inputs)[Track.WEAPON]


def test_weapon_off_target_banks_a_fate_point_then_guarantees_target():
    seq = Seq("302").threes(20).five("Mistsplitter Reforged", "Weapon")
    targets = {"w-a": "Splendor of Tranquil Waters"}
    state = weapon(seq, targets)
    assert state.five_stars[0].outcome is Outcome.OFF_TARGET
    assert state.fate_points == 1

    seq.threes(20).five("Splendor of Tranquil Waters", "Weapon")
    state = weapon(seq, targets)
    assert state.five_stars[1].outcome is Outcome.GUARANTEED
    assert state.fate_points == 0


def test_weapon_fate_points_reset_when_the_banner_changes():
    seq = Seq("302").threes(10).five("Skyward Harp", "Weapon")
    targets = {"w-a": "Splendor of Tranquil Waters", "w-b": "Absolution"}
    assert weapon(seq, targets).fate_points == 1
    seq.at(datetime(2026, 1, 22)).threes(1)
    state = weapon(seq, targets)
    assert state.fate_points == 0
    assert state.guarantee is Tri.YES  # the lost 75/25 still guarantees a featured weapon


def test_weapon_without_a_target_has_unknown_fate_points():
    seq = Seq("302").threes(10).five("Absolution", "Weapon")
    state = weapon(seq, {}, complete=True)
    assert state.five_stars[0].outcome is Outcome.FEATURED
    assert state.fate_points is None


# --- Full-history detection ---------------------------------------------------------------


def test_new_account_history_is_detected_as_complete():
    seq = Seq("100").four("Noelle").threes(19)
    seq.threes(56, gacha_type="301")
    assert history_looks_complete(seq.wishes)


def test_history_is_not_complete_without_beginners_first():
    seq = Seq("200").threes(5)
    seq.four("Noelle", gacha_type="100").threes(19, gacha_type="100")
    assert not history_looks_complete(seq.wishes)  # standard wishes came first
    assert not history_looks_complete(Seq("100").threes(10).wishes)  # only 10 of 20


# --- Imports & ordering -------------------------------------------------------------------


def _wish_sequences():
    def build(ranks: list[int]):
        seq = Seq()
        for r in ranks:
            if r == 5:
                seq.five("Furina")
            elif r == 4:
                seq.four()
            else:
                seq.threes(1)
        return seq.wishes

    return st.lists(st.sampled_from([3, 3, 3, 3, 3, 3, 4, 5]), min_size=1, max_size=200).map(build)


@given(_wish_sequences(), st.data())
def test_overlapping_imports_do_not_duplicate(wishes, data):
    a = data.draw(st.integers(0, len(wishes)))
    b = data.draw(st.integers(0, len(wishes)))
    first, second = wishes[: max(a, b)], wishes[min(a, b) :]
    assert dedupe_sorted(first + second) == wishes
    assert dedupe_sorted(second + first) == wishes


@given(_wish_sequences(), st.randoms())
def test_engine_is_order_independent(wishes, rnd):
    shuffled = wishes[:]
    rnd.shuffle(shuffled)
    a = compute_states(wishes, GAME, COMPLETE)[Track.CHARACTER]
    b = compute_states(shuffled, GAME, COMPLETE)[Track.CHARACTER]
    assert (a.pity5, a.pity4, a.guarantee, [r.pity for r in a.rows]) == (
        b.pity5,
        b.pity4,
        b.guarantee,
        [r.pity for r in b.rows],
    )


def test_times_are_irrelevant_to_order():
    seq = Seq().threes(3)
    w = seq.wishes
    reversed_times = [
        type(x)(**{**x.__dict__, "time": x.time - timedelta(days=i)}) for i, x in enumerate(w)
    ]
    assert [x.id for x in dedupe_sorted(reversed_times)] == [x.id for x in w]
