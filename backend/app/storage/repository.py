"""Profile-scoped data access. Every query goes through an account that belongs to a profile."""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import Iterable
from datetime import datetime

from sqlmodel import Session, delete, func, select

from app.pity.config import Track
from app.pity.engine import TrackOverride, Tri, Wish
from app.sources.common import ImportedWish

from .models import (
    Account,
    AccountProgress,
    AccountStatus,
    BalanceAnchor,
    BannerTarget,
    CurrencyLogEntry,
    CurrentTeam,
    Feedback,
    HoyolabLink,
    ImportRun,
    MapMark,
    PlayedTeams,
    Profile,
    ProfileKey,
    RosterSnapshot,
    SecondTeam,
    TrackSetting,
    WishlistEntry,
    WishRecord,
    as_utc,
    utcnow,
)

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


def login_device_id(s: Session, profile: Profile, new_id) -> str:
    """This profile's HoYoverse login device id, created (with `new_id()`) on first use."""
    if not profile.hoyo_device_id:
        profile.hoyo_device_id = new_id()
        s.add(profile)
        s.commit()
        s.refresh(profile)
    return profile.hoyo_device_id


def set_local_profile_key(s: Session) -> str:
    """Give the owner's profile a (new) private key, so it opens on the friends' site too."""
    profile = ensure_local_profile(s)
    key = secrets.token_urlsafe(24)
    profile.key_hash = hash_key(key)
    s.add(profile)
    s.commit()
    return key


def clear_local_profile_key(s: Session) -> None:
    profile = ensure_local_profile(s)
    profile.key_hash = None
    s.add(profile)
    s.commit()


def profile_by_key(s: Session, key: str) -> Profile | None:
    hashed = hash_key(key)
    profile = s.exec(select(Profile).where(Profile.key_hash == hashed)).first()
    if profile is None:
        extra = s.exec(select(ProfileKey).where(ProfileKey.key_hash == hashed)).first()
        profile = s.get(Profile, extra.profile_id) if extra else None
    return profile


def add_profile_key(s: Session, profile_id: str) -> str:
    """One more private key for a profile (another device); returned once, stored hashed."""
    key = secrets.token_urlsafe(24)
    s.add(ProfileKey(profile_id=profile_id, key_hash=hash_key(key)))
    s.commit()
    return key


def profile_is_empty(s: Session, profile_id: str) -> bool:
    return (
        s.exec(select(Account.id).where(Account.profile_id == profile_id)).first() is None
        and s.exec(select(HoyolabLink.id).where(HoyolabLink.profile_id == profile_id)).first()
        is None
    )


def profile_with_login(
    s: Session, hoyolab_id: str, uids: Iterable[str], other_than: str
) -> Profile | None:
    """A friend's profile (never the owner's) where this HoYoverse account is linked.

    `uids` are the ones HoYoverse itself returned for this login: one must belong to that
    link. The id alone proves nothing, since it comes from the visitor's own cookies."""
    link = s.exec(
        select(HoyolabLink)
        .join(Account, Account.link_id == HoyolabLink.id)
        .where(
            Account.profile_id == HoyolabLink.profile_id,
            Account.uid.in_(list(uids)),
            HoyolabLink.hoyolab_id == hoyolab_id,
            HoyolabLink.profile_id != other_than,
            HoyolabLink.profile_id != LOCAL_PROFILE_ID,
        )
        .order_by(HoyolabLink.updated_at.desc())
    ).first()
    return s.get(Profile, link.profile_id) if link else None


def schedule_deletion(s: Session, profile: Profile, when: datetime | None) -> Profile:
    profile.delete_after = when
    s.add(profile)
    s.commit()
    s.refresh(profile)
    return profile


def profiles_pending_deletion(s: Session) -> set[str]:
    return set(s.exec(select(Profile.id).where(Profile.delete_after.is_not(None))).all())


def profiles_due_for_deletion(s: Session, now: datetime) -> list[str]:
    rows = s.exec(select(Profile).where(Profile.delete_after.is_not(None))).all()
    return [p.id for p in rows if as_utc(p.delete_after) <= now]


def delete_profile(s: Session, profile_id: str) -> None:
    """Everything a profile has: its accounts and their data, logins, keys, reports."""
    for account in list_accounts(s, profile_id):
        delete_account(s, account)
    for model in (HoyolabLink, ImportRun, Feedback, ProfileKey):
        s.exec(delete(model).where(model.profile_id == profile_id))
    profile = s.get(Profile, profile_id)
    if profile is not None:
        s.delete(profile)
    s.commit()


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
    for model in (
        WishRecord,
        BannerTarget,
        TrackSetting,
        RosterSnapshot,
        AccountStatus,
        AccountProgress,
        PlayedTeams,
        CurrentTeam,
        SecondTeam,
        MapMark,
        WishlistEntry,
        CurrencyLogEntry,
        BalanceAnchor,
    ):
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


def load_records(s: Session, account_id: int) -> list:
    """Every stored wish with all its fields (rows with attribute access, e.g. `.item_id`),
    for the UIGF export. Plain columns rather than ORM objects: there can be thousands."""
    return list(
        s.exec(
            select(
                WishRecord.id,
                WishRecord.gacha_type,
                WishRecord.time,
                WishRecord.name,
                WishRecord.item_type,
                WishRecord.rank,
                WishRecord.item_id,
            ).where(WishRecord.account_id == account_id)
        ).all()
    )


def wish_fingerprint(s: Session, account_id: int) -> tuple[int, str | None, str | None]:
    """(count, highest id, lowest id) of an account's wishes. Wishes are only ever added
    (never edited or removed one by one), so this changes whenever anything new is stored."""
    count, top, bottom = s.exec(
        select(func.count(), func.max(WishRecord.id), func.min(WishRecord.id)).where(
            WishRecord.account_id == account_id
        )
    ).one()
    return count, top, bottom


def wish_count(s: Session, account_id: int) -> int:
    return s.exec(
        select(func.count()).select_from(WishRecord).where(WishRecord.account_id == account_id)
    ).one()


def load_wishes(s: Session, account_id: int) -> list[Wish]:
    # Just the columns the engine reads: no ORM objects (a long history has thousands).
    rows = s.exec(
        select(
            WishRecord.id,
            WishRecord.gacha_type,
            WishRecord.time,
            WishRecord.name,
            WishRecord.item_type,
            WishRecord.rank,
        ).where(WishRecord.account_id == account_id)
    ).all()
    return [
        Wish(id=i, gacha_type=g, time=t, name=n, item_type=k, rank=r) for i, g, t, n, k, r in rows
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


# --- HoYoverse links ----------------------------------------------------------------------


def list_links(s: Session, profile_id: str) -> list[HoyolabLink]:
    return list(s.exec(select(HoyolabLink).where(HoyolabLink.profile_id == profile_id)).all())


def get_link(s: Session, profile_id: str, link_id: int) -> HoyolabLink | None:
    link = s.get(HoyolabLink, link_id)
    return link if link is not None and link.profile_id == profile_id else None


def upsert_link(
    s: Session, profile_id: str, hoyolab_id: str, method: str, sealed: str
) -> HoyolabLink:
    link = s.exec(
        select(HoyolabLink).where(
            HoyolabLink.profile_id == profile_id, HoyolabLink.hoyolab_id == hoyolab_id
        )
    ).first()
    if link is None:
        link = HoyolabLink(
            profile_id=profile_id, hoyolab_id=hoyolab_id, method=method, cookies_encrypted=sealed
        )
    else:
        link.method, link.cookies_encrypted, link.last_error = method, sealed, None
        link.updated_at = utcnow()
    s.add(link)
    s.commit()
    s.refresh(link)
    return link


def update_link_cookies(s: Session, link_id: int, sealed: str) -> None:
    link = s.get(HoyolabLink, link_id)
    if link is not None:
        link.cookies_encrypted, link.updated_at = sealed, utcnow()
        s.add(link)
        s.commit()


def delete_link(s: Session, link: HoyolabLink) -> None:
    for account in s.exec(select(Account).where(Account.link_id == link.id)).all():
        account.link_id = None
        s.add(account)
    s.delete(link)
    s.commit()


def link_accounts(s: Session, link_id: int) -> list[Account]:
    return list(s.exec(select(Account).where(Account.link_id == link_id)).all())


# --- Rosters ------------------------------------------------------------------------------


def save_roster(s: Session, account_id: int, source: str, data: str) -> None:
    row = s.get(RosterSnapshot, (account_id, source)) or RosterSnapshot(
        account_id=account_id, source=source, data=data
    )
    row.data, row.fetched_at = data, utcnow()
    s.add(row)
    s.commit()


def get_roster(s: Session, account_id: int, source: str = "hoyolab") -> RosterSnapshot | None:
    return s.get(RosterSnapshot, (account_id, source))


def roster_fetched_at(s: Session, account_id: int, source: str) -> datetime | None:
    """When a roster snapshot was saved, without loading the snapshot itself."""
    return s.exec(
        select(RosterSnapshot.fetched_at).where(
            RosterSnapshot.account_id == account_id, RosterSnapshot.source == source
        )
    ).first()


def current_roster(s: Session, account_id: int) -> RosterSnapshot | None:
    """The best character list we have: HoYoLAB (every character) over the Enka showcase."""
    return get_roster(s, account_id, "hoyolab") or get_roster(s, account_id, "enka")


def has_roster(s: Session, account_id: int) -> bool:
    """Whether `current_roster` would find one, without loading the (large) roster itself."""
    return (
        s.exec(
            select(RosterSnapshot.source).where(
                RosterSnapshot.account_id == account_id,
                RosterSnapshot.source.in_(("hoyolab", "enka")),  # type: ignore[attr-defined]
            )
        ).first()
        is not None
    )


def delete_roster(s: Session, account_id: int, source: str) -> None:
    row = s.get(RosterSnapshot, (account_id, source))
    if row is not None:
        s.delete(row)
        s.commit()


# --- Live status --------------------------------------------------------------------------


def save_status(s: Session, account_id: int, data: str) -> None:
    row = s.get(AccountStatus, account_id) or AccountStatus(account_id=account_id, data=data)
    row.data, row.fetched_at = data, utcnow()
    s.add(row)
    s.commit()


def get_status(s: Session, account_id: int) -> AccountStatus | None:
    return s.get(AccountStatus, account_id)


def close_interrupted_runs(s: Session) -> int:
    """At startup: imports a restart cut off would otherwise stay "running" for ever."""
    rows = s.exec(select(ImportRun).where(ImportRun.status == "running")).all()
    for run in rows:
        run.status, run.finished_at = "error", utcnow()
        run.error_code = "interrupted"
        run.error_message = "The planner restarted during this. Please try again."
        s.add(run)
    s.commit()
    return len(rows)


def save_progress(s: Session, account_id: int, data: str) -> None:
    row = s.get(AccountProgress, account_id) or AccountProgress(account_id=account_id, data=data)
    row.data, row.fetched_at = data, utcnow()
    s.add(row)
    s.commit()


def get_progress(s: Session, account_id: int) -> AccountProgress | None:
    return s.get(AccountProgress, account_id)


def save_played(s: Session, account_id: int, data: str) -> None:
    row = s.get(PlayedTeams, account_id) or PlayedTeams(account_id=account_id, data=data)
    row.data, row.fetched_at = data, utcnow()
    s.add(row)
    s.commit()


def get_played(s: Session, account_id: int) -> PlayedTeams | None:
    return s.get(PlayedTeams, account_id)


def _team(s: Session, model: type[CurrentTeam] | type[SecondTeam], account_id: int):
    row = s.get(model, account_id)
    return json.loads(row.members) if row else None


def _save_team(s: Session, model, account_id: int, names: list[str] | None) -> None:
    row = s.get(model, account_id)
    if names is None:
        if row is not None:
            s.delete(row)
    else:
        row = row or model(account_id=account_id, members="[]")
        row.members, row.updated_at = json.dumps(names), utcnow()
        s.add(row)
    s.commit()


def current_team(s: Session, account_id: int) -> list[str] | None:
    """The player's current party (Team 1 in the Abyss), or None."""
    return _team(s, CurrentTeam, account_id)


def save_current_team(s: Session, account_id: int, names: list[str] | None) -> None:
    """Saves the player's current party; None forgets it."""
    _save_team(s, CurrentTeam, account_id, names)


def second_team(s: Session, account_id: int) -> list[str] | None:
    """The player's Team 2 for the Abyss's second half, or None."""
    return _team(s, SecondTeam, account_id)


def save_second_team(s: Session, account_id: int, names: list[str] | None) -> None:
    """Saves the player's Team 2; None forgets it."""
    _save_team(s, SecondTeam, account_id, names)


# --- Map page: spots the player ticked off -----------------------------------------------

MAX_MAP_MARKS = 50_000  # far more than every spot the Map page shows


def map_marks(s: Session, account_id: int) -> dict[int, list[int]]:
    """Map id → ticked spot ids."""
    out: dict[int, list[int]] = {}
    rows = s.exec(
        select(MapMark.map_id, MapMark.point_id)
        .where(MapMark.account_id == account_id)
        .order_by(MapMark.map_id, MapMark.point_id)
    )
    for map_id, point_id in rows:
        out.setdefault(map_id, []).append(point_id)
    return out


def set_map_marks(
    s: Session, account_id: int, map_id: int, point_ids: Iterable[int], done: bool
) -> None:
    ids = set(point_ids)
    if not ids:
        return
    have = set(
        s.exec(
            select(MapMark.point_id).where(
                MapMark.account_id == account_id,
                MapMark.map_id == map_id,
                MapMark.point_id.in_(ids),
            )
        )
    )
    if done:
        total = s.exec(
            select(func.count()).select_from(MapMark).where(MapMark.account_id == account_id)
        ).one()
        new = sorted(ids - have)[: max(0, MAX_MAP_MARKS - total)]
        s.add_all(MapMark(account_id=account_id, map_id=map_id, point_id=i) for i in new)
    elif have:
        s.exec(
            delete(MapMark).where(
                MapMark.account_id == account_id,
                MapMark.map_id == map_id,
                MapMark.point_id.in_(have),
            )
        )
    s.commit()


def all_links(s: Session) -> list[HoyolabLink]:
    return list(s.exec(select(HoyolabLink)).all())


# --- Wishlist -----------------------------------------------------------------------------


def wishlist(s: Session, account_id: int) -> list[WishlistEntry]:
    return list(
        s.exec(
            select(WishlistEntry)
            .where(WishlistEntry.account_id == account_id)
            .order_by(WishlistEntry.target_date)
        ).all()
    )


def add_wishlist(s: Session, entry: WishlistEntry) -> WishlistEntry:
    s.add(entry)
    s.commit()
    s.refresh(entry)
    return entry


def delete_wishlist(s: Session, account_id: int, entry_id: int) -> bool:
    entry = s.get(WishlistEntry, entry_id)
    if entry is None or entry.account_id != account_id:
        return False
    s.delete(entry)
    s.commit()
    return True


# --- Currency logs and balances ------------------------------------------------------------


def currency_log_ids(s: Session, account_id: int, kind: str) -> set[str]:
    return set(
        s.exec(
            select(CurrencyLogEntry.id).where(
                CurrencyLogEntry.account_id == account_id, CurrencyLogEntry.kind == kind
            )
        ).all()
    )


def add_currency_log(s: Session, account_id: int, kind: str, entries: list[dict]) -> int:
    known = currency_log_ids(s, account_id, kind)
    added = 0
    for e in entries:
        if e["id"] in known:
            continue
        known.add(e["id"])
        s.add(
            CurrencyLogEntry(
                account_id=account_id,
                kind=kind,
                id=e["id"],
                time=e["time"],
                amount=e["amount"],
                reason=e["reason"],
            )
        )
        added += 1
    s.commit()
    return added


def currency_changes(s: Session, account_id: int, kind: str) -> list[tuple[datetime, int]]:
    """(time, amount) of every logged change (columns only: logs run to thousands of rows)."""
    return [
        (t, a)
        for t, a in s.exec(
            select(CurrencyLogEntry.time, CurrencyLogEntry.amount).where(
                CurrencyLogEntry.account_id == account_id, CurrencyLogEntry.kind == kind
            )
        ).all()
    ]


def get_anchor(s: Session, account_id: int, kind: str) -> BalanceAnchor | None:
    return s.get(BalanceAnchor, (account_id, kind))


def set_anchor(s: Session, account_id: int, kind: str, balance: int) -> BalanceAnchor:
    row = s.get(BalanceAnchor, (account_id, kind)) or BalanceAnchor(
        account_id=account_id, kind=kind, balance=balance
    )
    row.balance, row.at = balance, utcnow()
    s.add(row)
    s.commit()
    s.refresh(row)
    return row


def clear_anchor(s: Session, account_id: int, kind: str) -> None:
    row = s.get(BalanceAnchor, (account_id, kind))
    if row is not None:
        s.delete(row)
        s.commit()


# --- Feedback -----------------------------------------------------------------------------


def add_feedback(s: Session, profile_id: str, page: str, message: str, contact: str) -> None:
    s.add(Feedback(profile_id=profile_id, page=page, message=message, contact=contact))
    s.commit()


def recent_feedback(s: Session, limit: int = 50) -> list[Feedback]:
    return list(s.exec(select(Feedback).order_by(Feedback.created_at.desc()).limit(limit)).all())
