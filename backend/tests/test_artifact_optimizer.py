"""The faster "who should wear what" makes exactly the moves the old optimizer made."""

import random

import artifact_reference as ref
import pytest

from app.recommend.artifacts import (
    MAX_ROLL,
    Piece,
    optimize,
    piece_value,
    rate,
    same_weights,
    verdict,
    weights,
)
from app.recommend.build import Profile

SETS = ["Crimson Witch of Flames", "Emblem of Severed Fate", "Noblesse Oblige", "Gilded Dreams"]
MAINS = {
    1: ["hp_flat"],
    2: ["atk_flat"],
    3: ["atk_pct", "hp_pct", "elemental_mastery", "energy_recharge"],
    4: ["atk_pct", "hp_pct", "pyro_dmg", "hydro_dmg", "elemental_mastery"],
    5: ["crit_rate", "crit_dmg", "atk_pct", "hp_pct", "healing_bonus"],
}


def _profile(rng: random.Random) -> Profile:
    scaling = rng.choice(["atk", "hp", "em", "def"])
    return Profile(
        role=rng.choice(["dps", "sub_dps", "support", "healer", "shielder"]),
        scaling=scaling,
        key_talents=("skill", "burst"),
        sands=tuple(rng.sample(MAINS[3], rng.randint(1, 2))),
        goblet=tuple(rng.sample(MAINS[4], rng.randint(1, 2))),
        circlet=tuple(rng.sample(MAINS[5], rng.randint(1, 3))),
        energy_recharge=rng.choice([110, 130, 150, 160]),
        crit=rng.random() < 0.6,
        sets=tuple(rng.sample(SETS, rng.randint(0, 2))),
    )


def _piece(rng: random.Random, i: int, location: str | None, slot: int | None = None) -> Piece:
    slot = slot or rng.randint(1, 5)
    main = rng.choice(MAINS[slot])
    keys = rng.sample([k for k in MAX_ROLL if k != main], rng.randint(2, 4))
    return Piece(
        id=f"p{i}",
        slot=slot,
        set=rng.choice(SETS),
        rarity=rng.choice([3, 4, 5, 5]),
        level=rng.choice([0, 4, 8, 12, 16, 20]),
        main=main,
        subs=tuple((k, round(MAX_ROLL[k] * rng.uniform(0.7, 3), 1)) for k in keys),
        location=location,
    )


def test_ratings_values_and_verdicts_match_the_old_ones():
    rng = random.Random(42)
    # Few distinct profiles, so some characters weigh substats alike (shared projections).
    kinds = [_profile(rng) for _ in range(4)]
    profiles = [(f"C{i}", rng.choice(kinds)) for i in range(10)]
    shared_weights, projections = same_weights(profiles), {}
    pieces = [_piece(rng, i, None) for i in range(1500)]  # kept alive, as in a request
    for p in pieces:
        name, profile = rng.choice(profiles)
        w = weights(profile)
        assert rate(p, profile) == ref.rate(p, profile)
        assert piece_value(p, profile, w) == ref.piece_value(p, profile, w)
        assert piece_value(p, profile, shared_weights[name], projections) == ref.piece_value(
            p, profile, w
        )
        some = profiles[: rng.randint(0, len(profiles))]
        want = ref.verdict(p, some)
        assert verdict(p, some) == want
        assert verdict(p, some, {n: weights(pr) for n, pr in some}) == want
        assert verdict(p, some, shared_weights, projections) == want
    assert len({id(w) for w in shared_weights.values()}) <= len(kinds)


def test_an_unknown_rarity_is_still_rejected():
    profile = _profile(random.Random(1))
    odd = Piece(id="x", slot=4, set="", rarity=7, level=0, main="hp_flat", subs=())
    for check in (
        lambda: piece_value(odd, profile, weights(profile)),
        lambda: verdict(odd, [("A", profile)]),
    ):
        with pytest.raises(KeyError):
            check()


def _plan(wear):
    return {name: [(slot, p) for slot, p in worn.items()] for name, worn in wear.items()}


@pytest.mark.parametrize("seed", range(6))
def test_same_moves_as_the_old_optimizer(seed):
    rng = random.Random(seed)
    for _ in range(6):
        names = [f"C{i}" for i in range(rng.choice([1, 3, 6, 10]))]
        kinds = [_profile(rng) for _ in range(2)]  # some characters weigh stats alike
        characters = [
            (n, rng.choice(kinds) if rng.random() < 0.5 else _profile(rng)) for n in names
        ]
        others = ["Outsider"]  # wears pieces but isn't being dressed
        pieces = []
        for who in [*names, *others]:
            for slot in rng.sample(range(1, 6), rng.randint(0, 5)):
                pieces.append(_piece(rng, len(pieces), who, slot))
        for _ in range(rng.choice([0, 10, 60])):
            pieces.append(_piece(rng, len(pieces), None))
        rng.shuffle(pieces)
        rounds = rng.choice([1, 5, 60])
        assert _plan(optimize(characters, pieces, rounds)) == _plan(
            ref.optimize(characters, pieces, rounds)
        )
