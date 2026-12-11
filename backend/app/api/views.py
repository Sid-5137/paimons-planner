"""Engine state → JSON for the frontend. Wish ids stay strings throughout."""

from __future__ import annotations

from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from threading import Lock

from sqlmodel import Session

from app.gamedata.catalog import Catalog, RegionGameData
from app.gamedata.regions import REGION_LABEL, utc_offset
from app.pity.config import DEFAULT_RULES, FeaturedRule, Track
from app.pity.engine import (
    EngineInputs,
    TrackOverride,
    TrackState,
    WishRow,
    compute_states,
    history_looks_complete,
)
from app.pity.stats import track_stats
from app.storage import repository as repo
from app.storage.models import Account, utc_iso

TRACK_ORDER = (Track.CHARACTER, Track.WEAPON, Track.CHRONICLED, Track.STANDARD, Track.BEGINNER)
TRACK_LABEL = {
    Track.CHARACTER: "Character Event",
    Track.WEAPON: "Weapon Event",
    Track.CHRONICLED: "Chronicled Wish",
    Track.STANDARD: "Standard Wish",
    Track.BEGINNER: "Beginners' Wish",
}


def server_now(region: str | None) -> datetime:
    return (datetime.now(UTC) + timedelta(hours=utc_offset(region))).replace(tzinfo=None)


STATES_KEPT = 16  # accounts whose engine state stays worked out, per catalog
_STATES_LOCK = Lock()


def compute(s: Session, account: Account, catalog: Catalog):
    """Returns (game data, engine inputs, states, whether full history was auto-detected).

    The result is kept (on the catalog, so a game-data update starts afresh) until the
    account's wishes or settings change. Wishes are only ever added, never edited, so their
    count and id range tell whether there's anything new. Callers only read the result."""
    game = catalog.for_region(utc_offset(account.region))
    overrides = repo.track_overrides(s, account.id)
    targets = repo.targets(s, account.id)
    key = (
        account.id,
        account.uid,
        str(account.created_at),
        account.region,
        repo.wish_fingerprint(s, account.id),
        tuple(sorted((t.value, o) for t, o in overrides.items())),
        tuple(sorted(targets.items())),
    )
    kept: OrderedDict = catalog._memo.setdefault("engine_states", OrderedDict())
    with _STATES_LOCK:
        hit = kept.get(key)
        if hit is not None:
            kept.move_to_end(key)
            return (game, *hit)
    wishes = repo.load_wishes(s, account.id)
    detected = history_looks_complete(wishes)
    if detected:
        # A user's explicit setting for a track still wins.
        for track in Track:
            overrides.setdefault(track, TrackOverride(history_complete=True))
    inputs = EngineInputs(targets=targets, overrides=overrides)
    states = compute_states(wishes, game, inputs)
    with _STATES_LOCK:
        kept[key] = (inputs, states, detected)
        while len(kept) > STATES_KEPT:
            kept.popitem(last=False)
    return game, inputs, states, detected


def item_view(catalog: Catalog, name: str) -> dict:
    item = catalog.items.get(name)
    return {
        "name": name,
        "icon": item.icon if item else None,
        "side_icon": item.side_icon if item else None,
        "rarity": item.rarity if item else None,
        "element": item.element if item else None,
        "kind": item.kind if item else None,
    }


def row_view(row: WishRow, catalog: Catalog) -> dict:
    w = row.wish
    item = catalog.items.get(w.name)
    return {
        "id": w.id,
        "time": w.time.isoformat(sep=" "),
        "name": w.name,
        "item_type": w.item_type,
        "rank": w.rank,
        "gacha_type": w.gacha_type,
        "track": w.track.value,
        "pity": row.pity,
        "outcome": row.outcome.value if row.outcome else None,
        "banner_id": row.banner_id,
        "icon": item.icon if item else None,
        "element": item.element if item else None,
    }


def banner_view(banner, catalog: Catalog, now: datetime, target: str | None) -> dict:
    spec = next((b for b in catalog.banners if b.id == banner.id), None)
    left = banner.end - now
    return {
        "id": banner.id,
        "gacha_type": banner.gacha_type,
        "name": spec.name if spec else None,
        "version": spec.version if spec else None,
        "start": banner.start.isoformat(sep=" "),
        "end": banner.end.isoformat(sep=" "),
        "days_left": max(0.0, round(left.total_seconds() / 86400, 2)),
        "featured5": [item_view(catalog, n) for n in banner.featured5],
        "featured4": [item_view(catalog, n) for n in banner.featured4],
        "target": target,
    }


def track_view(
    track: Track,
    st: TrackState | None,
    game: RegionGameData,
    inputs: EngineInputs,
    catalog: Catalog,
    now: datetime,
) -> dict:
    tr = DEFAULT_RULES.tracks[track]
    rule = tr.featured_rule
    active = sorted(game.active(track, now), key=lambda b: b.gacha_type)
    banners = [banner_view(b, catalog, now, inputs.targets.get(b.id)) for b in active]
    uses_target = rule in (FeaturedRule.EPITOMIZED, FeaturedRule.CHRONICLED)
    ov = inputs.overrides.get(track)
    out = {
        "track": track.value,
        "label": TRACK_LABEL[track],
        "total_pulls": st.total_pulls if st else 0,
        "pity5": st.pity5 if st else 0,
        "pity5_exact": st.pity5_exact if st else bool(ov and ov.history_complete),
        "pity4": st.pity4 if st else 0,
        "pity4_exact": st.pity4_exact if st else bool(ov and ov.history_complete),
        "hard_pity5": tr.five.hard,
        "soft_pity5": tr.five.soft_start,
        "hard_pity4": tr.four.hard,
        "guarantee": None,
        "radiance": None,
        "fate_points": None,
        "fate_points_max": tr.fate_points_max or None,
        "banners": banners,
        "needs_target": uses_target and any(b["target"] is None for b in banners),
        "five_stars": [],
        "anomalies": st.anomalies if st else [],
        "stats": None,
        "override": {
            "history_complete": bool(ov and ov.history_complete),
            "guarantee": ov.guarantee.value if ov and ov.guarantee else None,
            "radiance": ov.radiance if ov else None,
        },
    }
    if rule in (FeaturedRule.FIFTY_FIFTY, FeaturedRule.EPITOMIZED):
        out["guarantee"] = st.guarantee.value if st else "unknown"
    if track is Track.CHARACTER and DEFAULT_RULES.radiance is not None:
        possible = sorted(st.radiance) if st and st.radiance is not None else [0, 1, 2, 3]
        out["radiance"] = {
            "possible": possible,
            "value": possible[0] if len(possible) == 1 else None,
            "max": DEFAULT_RULES.radiance.max_counter,
        }
    if uses_target:
        out["fate_points"] = st.fate_points if st else None
        # Fate points go when a banner ends, whether or not there's been a pull since.
        last = game.banner(st.banner_id) if st and st.banner_id else None
        if tr.fate_points_reset_at_banner_end and last is not None and now > last.end:
            out["fate_points"] = 0
    if st:
        out["five_stars"] = [row_view(r, catalog) for r in reversed(st.five_stars)]
    if st and st.total_pulls:
        stats = track_stats(st)
        out["stats"] = {
            "five_count": stats.five_count,
            "avg_pity5": stats.avg_pity5,
            "known_pity_count": stats.known_pity_count,
            "pity_luck": stats.pity_luck,
            "fifty_fifty_won": stats.fifty_fifty_won,
            "fifty_fifty_lost": stats.fifty_fifty_lost,
            "fifty_fifty_luck": stats.fifty_fifty_luck,
            "four_count": stats.four_count,
            "avg_pity4": stats.avg_pity4,
        }
    return out


def account_summary(s: Session, account: Account) -> dict:
    return {
        "uid": account.uid,
        "region": account.region,
        "region_label": REGION_LABEL.get(account.region or "", "Unknown"),
        "wish_count": repo.wish_count(s, account.id),
        "link_id": account.link_id,
        "nickname": account.nickname,
        "adventure_rank": account.adventure_rank,
        "has_characters": repo.has_roster(s, account.id),
        "last_import_at": utc_iso(account.last_import_at),
    }


def overview(s: Session, account: Account, catalog: Catalog) -> dict:
    game, inputs, states, detected = compute(s, account, catalog)
    now = server_now(account.region)
    return {
        **account_summary(s, account),
        "server_time": now.isoformat(sep=" "),
        "full_history_detected": detected,
        "tracks": [
            track_view(t, states.get(t), game, inputs, catalog, now)
            for t in TRACK_ORDER
            if t is not Track.BEGINNER or t in states
        ],
    }
