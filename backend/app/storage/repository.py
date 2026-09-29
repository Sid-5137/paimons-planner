"""Profile-scoped data access. Every query goes through an account that belongs to a profile."""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Iterable

from sqlmodel import Session, delete, select

from app.pity.config import Track
from app.pity.engine import TrackOverride, Tri, Wish
from app.sources.common import ImportedWish

from .models import Account, BannerTarget, ImportRun, Profile, TrackSetting, WishRecord, utcnow

LOCAL_PROFILE_ID = "local"


# --- Profiles ---------------------------------------------------------------------------


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def ensure_local_profile(s: Session) -> Profile:
    profile = s.get(Profile, LOCAL_PROFILE_ID)
    if profile is None:
        profile = Profile(id=LOCAL_PROFILE_ID)
        s.add(profile)
        s.commit()
        s.refresh(profile)
    return profile


def create_keyed_profile(s: Session) -> tuple[Profile, str]:
    """Hosted mode: a new profile plus its private key (returned once, stored hashed)."""
    key = secrets.token_urlsafe(24)
    profile = Profile(id=secrets.token_hex(8), key_hash=hash_key(key))
    s.add(profile)
    s.commit()
    s.refresh(profile)
    return profile, key


def profile_by_key(s: Session, key: str) -> Profile | None:
    return s.exec(select(Profile).where(Profile.key_hash == hash_key(key))).first()


# --- Accounts ---------------------------------------------------------------------------


def list_accounts(s: Session, profile_id: str) -> list[Account]:
    return list(s.exec(select(Account).where(Account.profile_id == profile_id)).all())


def get_account(s: Session, profile_id: str, uid: str) -> Account | None:
    return s.exec(
        select(Account).where(Account.profile_id == profile_id, Account.uid == uid)
    ).first()


def get_or_create_account(s: Session, profile_id: str, uid: str, region: str | None) -> Account:
    account = get_account(s, profile_id, uid)
    if account is None:
        account = Account(profile_id=profile_id, uid=uid, region=region)
        s.add(account)
        s.commit()
        s.refresh(account)
    elif region and account.region != region:
        account.region = region
        s.add(account)
        s.commit()
    return account


def delete_account(s: Session, account: Account) -> None:
    for model in (WishRecord, BannerTarget, TrackSetting):
        s.exec(delete(model).where(model.account_id == account.id))
    s.exec(delete(ImportRun).where(ImportRun.account_id == account.id))
    s.delete(account)
    s.commit()


# --- Wishes -----------------------------------------------------------------------------


def known_ids(s: Session, account_id: int) -> set[str]:
    return set(s.exec(select(WishRecord.id).where(WishRecord.account_id == account_id)).all())


def add_wishes(s: Session, account_id: int, wishes: Iterable[ImportedWish], source: str) -> int:
    """Insert wishes whose id isn't stored yet. Returns how many were added."""
    existing = known_ids(s, account_id)
    added = 0
    for w in wishes:
        if w.id in existing:
            continue
        existing.add(w.id)
        s.add(
            WishRecord(
                account_id=account_id,
                id=w.id,
                gacha_type=w.gacha_type,
                time=w.time,
                name=w.name,
                item_type=w.item_type,
                rank=w.rank,
                item_id=w.item_id,
                source=source,
            )
        )
        added += 1
    account = s.get(Account, account_id)
    if account is not None:
        account.last_import_at = utcnow()
        s.add(account)
    s.commit()
    return added


def load_records(s: Session, account_id: int) -> list[WishRecord]:
    return list(s.exec(select(WishRecord).where(WishRecord.account_id == account_id)).all())


def load_wishes(s: Session, account_id: int) -> list[Wish]:
    return [
        Wish(
            id=r.id,
            gacha_type=r.gacha_type,
            time=r.time,
            name=r.name,
            item_type=r.item_type,
            rank=r.rank,
        )
        for r in load_records(s, account_id)
    ]


# --- User inputs ------------------------------------------------------------------------


def targets(s: Session, account_id: int) -> dict[str, str]:
    rows = s.exec(select(BannerTarget).where(BannerTarget.account_id == account_id)).all()
    return {r.banner_id: r.target for r in rows}


def set_target(s: Session, account_id: int, banner_id: str, target: str | None) -> None:
    row = s.get(BannerTarget, (account_id, banner_id))
    if target is None:
        if row is not None:
            s.delete(row)
    elif row is None:
        s.add(BannerTarget(account_id=account_id, banner_id=banner_id, target=target))
    else:
        row.target = target
        s.add(row)
    s.commit()


def track_overrides(s: Session, account_id: int) -> dict[Track, TrackOverride]:
    rows = s.exec(select(TrackSetting).where(TrackSetting.account_id == account_id)).all()
    return {
        Track(r.track): TrackOverride(
            history_complete=r.history_complete,
            guarantee=Tri(r.guarantee) if r.guarantee else None,
            radiance=r.radiance,
        )
        for r in rows
    }


def set_track_override(
    s: Session,
    account_id: int,
    track: Track,
    history_complete: bool,
    guarantee: Tri | None,
    radiance: int | None,
) -> None:
    row = s.get(TrackSetting, (account_id, track.value)) or TrackSetting(
        account_id=account_id, track=track.value
    )
    row.history_complete = history_complete
    row.guarantee = guarantee.value if guarantee and guarantee is not Tri.UNKNOWN else None
    row.radiance = radiance
    s.add(row)
    s.commit()


# --- Import runs ------------------------------------------------------------------------


def create_import_run(s: Session, profile_id: str, source: str) -> ImportRun:
    run = ImportRun(id=secrets.token_hex(8), profile_id=profile_id, source=source)
    s.add(run)
    s.commit()
    s.refresh(run)
    return run


def get_import_run(s: Session, profile_id: str, run_id: str) -> ImportRun | None:
    run = s.get(ImportRun, run_id)
    return run if run is not None and run.profile_id == profile_id else None
