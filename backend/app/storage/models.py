"""Database tables. Secrets (authkeys, cookies) never appear here."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import NaiveDatetime
from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(t: datetime | None) -> datetime | None:
    """Times are stored in UTC, but SQLite hands them back without a zone: put it back."""
    if t is None:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def utc_iso(t: datetime | None) -> str | None:
    """A stored time for the API, e.g. "2026-10-01T14:52:13Z"."""
    t = as_utc(t)
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z") if t else None


class Profile(SQLModel, table=True):
    id: str = Field(primary_key=True)
    key_hash: str | None = Field(default=None, index=True)  # hosted mode only
    created_at: datetime = Field(default_factory=utcnow)
    # The "device" this profile logs in to HoYoverse from. Reusing it means HoYoverse asks
    # for an email code once, not on every attempt.
    hoyo_device_id: str | None = None
    # The name the person picks when setting up (shown instead of in-game names).
    username: str | None = None
    # An admin on the public site (only the owner can grant it), unlocked with this passcode.
    is_admin: bool | None = None
    admin_pass_hash: str | None = None
    # "Delete my account": everything goes for good after this time, unless it's cancelled.
    delete_after: datetime | None = None


class ProfileKey(SQLModel, table=True):
    """Another private key for a profile: a device that got in by logging in with HoYoverse."""

    id: int | None = Field(default=None, primary_key=True)
    profile_id: str = Field(foreign_key="profile.id", index=True)
    key_hash: str = Field(index=True)
    created_at: datetime = Field(default_factory=utcnow)


class Account(SQLModel, table=True):
    """One game UID inside a profile."""

    __table_args__ = (UniqueConstraint("profile_id", "uid"),)

    id: int | None = Field(default=None, primary_key=True)
    profile_id: str = Field(foreign_key="profile.id", index=True)
    uid: str = Field(index=True)
    region: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    last_import_at: datetime | None = None
    # Set when this UID belongs to a linked HoYoverse account (HoyolabLink.id).
    link_id: int | None = None
    nickname: str | None = None
    adventure_rank: int | None = None


class WishRecord(SQLModel, table=True):
    __tablename__ = "wish"

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    id: str = Field(primary_key=True)  # 19-digit string; never convert to a JS number
    gacha_type: str  # raw value; "400" is kept as-is and grouped with "301" by the engine
    time: NaiveDatetime  # server-local, as the game reports it
    name: str
    item_type: str
    rank: int
    item_id: str | None = None
    source: str  # "api" | "uigf"
    imported_at: datetime = Field(default_factory=utcnow)


class ImportRun(SQLModel, table=True):
    id: str = Field(primary_key=True)
    profile_id: str = Field(index=True)
    account_id: int | None = None
    source: str
    status: str = "running"  # running | done | error
    stage: str | None = None  # human-readable progress, e.g. "Character Event, page 3"
    pages: int = 0
    fetched: int = 0
    added: int = 0
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None


class BannerTarget(SQLModel, table=True):
    """The weapon (Epitomized Path) or chronicled target the user chose on a banner."""

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    banner_id: str = Field(primary_key=True)
    target: str


class HoyolabLink(SQLModel, table=True):
    """A linked HoYoverse account. Its login cookies are stored only encrypted."""

    id: int | None = Field(default=None, primary_key=True)
    profile_id: str = Field(index=True)
    hoyolab_id: str = Field(index=True)  # account_id_v2 / ltuid_v2
    method: str  # "password" | "cookies"
    cookies_encrypted: str
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    last_sync_at: datetime | None = None
    last_error: str | None = None


class RosterSnapshot(SQLModel, table=True):
    """Latest character roster for a UID from one source, as normalized JSON."""

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    source: str = Field(primary_key=True)  # "hoyolab" (later: "enka", "good")
    fetched_at: datetime = Field(default_factory=utcnow)
    data: str  # JSON


class AccountStatus(SQLModel, table=True):
    """Latest live status for a UID: real-time notes and traveler's diary (JSON)."""

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    fetched_at: datetime = Field(default_factory=utcnow)
    data: str


class AccountProgress(SQLModel, table=True):
    """Latest exploration for a UID from the Battle Chronicle: chests opened and oculi found
    by kind, and how much of each region is explored (JSON)."""

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    fetched_at: datetime = Field(default_factory=utcnow)
    data: str


class PlayedTeams(SQLModel, table=True):
    """The teams a UID took into Spiral Abyss, Imaginarium Theater and Stygian Onslaught,
    from the Battle Chronicle (JSON)."""

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    fetched_at: datetime = Field(default_factory=utcnow)
    data: str


class CurrentTeam(SQLModel, table=True):
    """The party a player says they use now (HoYoLAB doesn't share the in-game party):
    four character names, JSON."""

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    updated_at: datetime = Field(default_factory=utcnow)
    members: str


class SecondTeam(SQLModel, table=True):
    """The player's Team 2 for Spiral Abyss (the second half): four character names, JSON.
    Never shares a character with `CurrentTeam` (Team 1); the API refuses a save that would."""

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    updated_at: datetime = Field(default_factory=utcnow)
    members: str


class MapMark(SQLModel, table=True):
    """A spot on the Map page the player ticked off (a chest opened, an oculus collected).
    Spot ids are the HoYoLAB map's."""

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    map_id: int = Field(primary_key=True)
    point_id: int = Field(primary_key=True)
    created_at: datetime = Field(default_factory=utcnow)


class WishlistEntry(SQLModel, table=True):
    """A character or weapon the player is saving for, and when they expect it."""

    id: int | None = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="account.id", index=True)
    name: str
    kind: str  # character | weapon
    copies: int = 1  # characters: C0 = 1 copy; weapons: R1 = 1 copy
    target_label: str | None = None  # e.g. "7.2 phase 2 (expected)"
    target_date: NaiveDatetime | None = None  # server-local
    created_at: datetime = Field(default_factory=utcnow)


class CurrencyLogEntry(SQLModel, table=True):
    """One line of the in-game transaction log (primogems, Genesis Crystals, resin)."""

    __tablename__ = "currencylog"

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    kind: str = Field(primary_key=True)  # primogem | crystal | resin
    id: str = Field(primary_key=True)
    time: datetime
    amount: int
    reason: str


class BalanceAnchor(SQLModel, table=True):
    """A balance the player told us, so later log entries can keep it up to date."""

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    kind: str = Field(primary_key=True)
    balance: int
    at: datetime = Field(default_factory=utcnow)


class TrackSetting(SQLModel, table=True):
    """What the user told us about state before their earliest imported wish."""

    account_id: int = Field(foreign_key="account.id", primary_key=True)
    track: str = Field(primary_key=True)
    history_complete: bool = False
    guarantee: str | None = None  # "yes" | "no"
    radiance: int | None = None


class LoginGuard(SQLModel, table=True):
    """HoYoverse's email-code limits for one login name, so a restart can't forget them: when
    codes were emailed and until when HoYoverse said to stop (JSON). The name itself is never
    stored, only a keyed hash of it (services/login_guard.py)."""

    account_hash: str = Field(primary_key=True)
    updated_at: datetime = Field(default_factory=utcnow)
    data: str


class Feedback(SQLModel, table=True):
    """A "report a problem" message from a visitor (shown on the admin console)."""

    id: int | None = Field(default=None, primary_key=True)
    profile_id: str = Field(index=True)
    created_at: datetime = Field(default_factory=utcnow)
    page: str = ""
    message: str
    contact: str = ""
