"""Game data loaded from data/*.yaml.

Banner times in the data files are either absolute (with a UTC offset, e.g. version
updates that roll out worldwide at once) or server-local (no offset, e.g. phase-2
banners that open at 18:00 on every server). `for_region` turns them all into the
server-local time that wish records use.
"""

from __future__ import annotations

import bisect
import json
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from functools import cached_property
from pathlib import Path

import yaml

from app.pity.config import Track
from app.pity.engine import Banner
from app.recommend.build import Profile, derive_profile, profile_from_yaml
from app.recommend.roles import RoleInfo, classify
from app.recommend.sets import Wearer
from app.recommend.sets import suggest as suggest_sets


@dataclass(frozen=True)
class StandardEntry:
    name: str
    kind: str  # "character" | "weapon"
    since: date | None = None  # joined the standard pool (server-local date)
    until: date | None = None  # left it


@dataclass(frozen=True)
class BannerSpec:
    id: str
    gacha_type: str  # "301" | "400" | "302" | "500" | "200"
    version: str
    phase: int | None
    start: datetime  # aware = absolute instant; naive = server-local
    end: datetime
    featured5: tuple[str, ...]
    featured4: tuple[str, ...] = ()
    name: str | None = None


@dataclass(frozen=True)
class Item:
    name: str
    kind: str  # "character" | "weapon"
    rarity: int
    id: str | None = None
    element: str | None = None
    weapon_type: str | None = None
    icon: str | None = None
    side_icon: str | None = None
    kit: dict | None = None  # characters: facts derived from game data (scaling, burst cost…)
    material_series: int | None = None  # weapons: ascension material series (data/farming.yaml)
    release: str | None = None  # "YYYY-MM-DD" the item came out (characters)


def _parse_time(value) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    return datetime.fromisoformat(str(value).replace(" ", "T", 1))


def _parse_date(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value if not isinstance(value, datetime) else value.date()
    return date.fromisoformat(str(value))


_STAMP = re.compile(r"on (\d{4}-\d{2}-\d{2})")


def data_stamp(path: Path) -> str:
    """The date in a generated file's header ("GENERATED … on 2026-09-30"), or ''."""
    try:
        with path.open(encoding="utf-8") as f:
            m = _STAMP.search(f.readline())
    except OSError:
        return ""
    return m.group(1) if m else ""


def _freshness(folder: Path) -> tuple[int, str, float]:
    """(generator version, header date, file time) of a folder's generated files."""
    items = folder / "items.yaml"
    try:
        version = int(
            json.loads((folder / "snap_meta.json").read_text("utf-8")).get("_generator", 1)
        )
    except (OSError, ValueError, AttributeError):
        version = 1
    try:
        mtime = items.stat().st_mtime
    except OSError:
        mtime = 0.0
    return version, data_stamp(items), mtime


def generated_dir(data_dir: Path, overlay_dir: Path | None) -> Path:
    """Where to read generated files from: the app's own refresh (overlay) when it's at
    least as fresh as the repo's data/ (newer generator first, then date, then file time),
    else data/. Always a whole set from one folder."""
    if overlay_dir is None or not (overlay_dir / "items.yaml").exists():
        return data_dir
    return overlay_dir if _freshness(overlay_dir) >= _freshness(data_dir) else data_dir


# libyaml's C loader parses our data files about 9x faster than the pure-Python one.
_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _read_yaml(path: Path):
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as f:
        return yaml.load(f, Loader=_YAML_LOADER)  # noqa: S506 (a safe loader)


# The game data leaves out the two Travelers (their element changes); HoYoLAB tells them
# apart by character id: 10000005 is Aether, 10000007 is Lumine.
TRAVELER_ICONS = {
    "10000005": ("UI_AvatarIcon_PlayerBoy", "UI_AvatarIcon_Side_PlayerBoy"),
    "10000007": ("UI_AvatarIcon_PlayerGirl", "UI_AvatarIcon_Side_PlayerGirl"),
}


@dataclass
class Catalog:
    standard: list[StandardEntry] = field(default_factory=list)
    banners: list[BannerSpec] = field(default_factory=list)
    items: dict[str, Item] = field(default_factory=dict)
    profiles: dict[str, Profile] = field(default_factory=dict)
    party_rules: dict[str, list] = field(default_factory=dict)
    support_value: dict[str, int] = field(default_factory=dict)
    # The Traveler isn't in the generated game data, and their kit depends on the element
    # they use: element → kit facts, hand-written in data/traveler.yaml.
    traveler: dict[str, dict] = field(default_factory=dict)
    # Roles we set by hand where a kit's text misleads the classifier (data/roles.yaml).
    role_overrides: dict[str, dict] = field(default_factory=dict)
    endgame: dict = field(default_factory=dict)  # Abyss / Theater / Onslaught schedules
    endgame_rules: dict = field(default_factory=dict)  # hand-maintained (Theater difficulties)
    farming: dict = field(default_factory=dict)  # domain series: region and weekdays
    artifact_sets: list = field(default_factory=list)  # [{name, pieces, bonuses, icon}]
    artifact_rules: dict = field(default_factory=dict)  # sets never to suggest
    data_date: str | None = None  # when the generated files were made
    data_refreshed: bool = False  # True: from the app's daily refresh, not the repo
    _profile_cache: dict = field(default_factory=dict, repr=False, compare=False)
    _regions: dict = field(default_factory=dict, repr=False, compare=False)
    # Results worked out from this game data (they go when the catalog is replaced).
    _memo: dict = field(default_factory=dict, repr=False, compare=False)

    def kit_for(self, name: str, element: str | None = None) -> dict | None:
        """A character's kit facts (the Traveler's for the element they use now)."""
        if name == "Traveler":
            return self.traveler.get(element or "")
        item = self.items.get(name)
        return item.kit if item else None

    def profile_for(self, name: str, element: str) -> Profile:
        """Our curated profile if we have one, else one derived from game-data facts (with
        artifact sets picked from the sets' bonus text)."""
        key = (name, element)
        cached = self._profile_cache.get(key)
        if cached is not None:
            return cached
        item = self.items.get(name)
        base = self.profiles.get(name) or derive_profile(self.kit_for(name, element))
        profile = base.resolved(element)
        if name not in self.profiles:  # derived: the role comes from the role classifier
            kit = self.kit_for(name, element) or {}
            role = self.role_for(name, element).engine_role(
                bool(kit.get("heals")), bool(kit.get("shields"))
            )
            profile = replace(profile, role=role)
        if not profile.sets and self.artifact_sets:
            kit = self.kit_for(name, element) or {}
            wearer = Wearer(
                element=element,
                scaling=profile.scaling,
                role=profile.role,
                weapon_type=item.weapon_type if item else None,
                burst_cost=kit.get("burst_cost"),
                physical="physical_dmg" in profile.goblet,
                team=kit.get("team") or {},
            )
            profile = replace(
                profile, sets=suggest_sets(wearer, self.artifact_sets, self.artifact_rules)
            )
        self._profile_cache[key] = profile
        return profile

    def role_for(self, name: str, element: str | None = None) -> RoleInfo:
        """Main DPS, Sub-DPS or Support, with tags and reasons (app/recommend/roles.py)."""
        key = ("role", name, element)
        cached = self._profile_cache.get(key)
        if cached is not None:
            return cached
        kit = self.kit_for(name, element) or {}
        curated = self.profiles.get(name)
        ours = self.role_overrides.get(name)
        if ours is None and kit.get("role"):  # the Traveler (data/traveler.yaml)
            ours = {"role": kit["role"], "also": kit.get("also") or []}
        if element is None and (item := self.items.get(name)):
            element = item.element
        info = classify(kit, element, curated.role if curated else None, ours)
        self._profile_cache[key] = info
        return info

    def character_icons(
        self, name: str, char_id: str | None = None
    ) -> tuple[str | None, str | None]:
        """(icon, side icon) for an owned character; the Traveler's depends on which one."""
        if char_id and str(char_id) in TRAVELER_ICONS:
            return TRAVELER_ICONS[str(char_id)]
        item = self.items.get(name)
        return (item.icon, item.side_icon) if item else (None, None)

    @classmethod
    def load(cls, data_dir: Path, overlay_dir: Path | None = None) -> Catalog:
        """Hand-maintained files come from `data_dir`; generated ones from whichever of
        `data_dir` and `overlay_dir` (the app's daily refresh) is newer."""
        gen_dir = generated_dir(data_dir, overlay_dir)
        std_raw = _read_yaml(data_dir / "standard_pool.yaml") or {}
        standard = [
            StandardEntry(
                name=e["name"],
                kind=kind,
                since=_parse_date(e.get("since")),
                until=_parse_date(e.get("until")),
            )
            for kind, key in (("character", "characters"), ("weapon", "weapons"))
            for e in std_raw.get(key, []) or []
        ]
        banners = [
            BannerSpec(
                id=str(b["id"]),
                gacha_type=str(b["gacha_type"]),
                version=str(b.get("version", "")),
                phase=b.get("phase"),
                start=_parse_time(b["start"]),
                end=_parse_time(b["end"]),
                featured5=tuple(b.get("featured5") or ()),
                featured4=tuple(b.get("featured4") or ()),
                name=b.get("name"),
            )
            for b in (_read_yaml(gen_dir / "banners.yaml") or [])
        ]
        items_raw = _read_yaml(gen_dir / "items.yaml") or []
        items = {
            i["name"]: Item(
                name=i["name"],
                kind=i["kind"],
                rarity=int(i["rarity"]),
                id=str(i["id"]) if i.get("id") is not None else None,
                element=i.get("element"),
                weapon_type=i.get("weapon_type"),
                icon=i.get("icon"),
                side_icon=i.get("side_icon"),
                kit=i.get("kit"),
                material_series=i.get("material_series"),
                release=str(i["release"]) if i.get("release") else None,
            )
            for i in items_raw
        }
        profiles = {
            name: profile_from_yaml(data)
            for name, data in (_read_yaml(data_dir / "profiles.yaml") or {}).items()
        }
        rules = _read_yaml(data_dir / "party_rules.yaml") or {}
        support = rules.pop("support_value", {}) or {}
        traveler = (_read_yaml(data_dir / "traveler.yaml") or {}).get("elements") or {}
        role_overrides = _read_yaml(data_dir / "roles.yaml") or {}
        return cls(
            standard=standard,
            banners=banners,
            items=items,
            profiles=profiles,
            party_rules=rules,
            support_value=support,
            traveler=traveler,
            role_overrides=role_overrides,
            endgame=_read_yaml(gen_dir / "endgame.yaml") or {},
            endgame_rules=_read_yaml(data_dir / "endgame_rules.yaml") or {},
            farming=_read_yaml(gen_dir / "farming.yaml") or {},
            artifact_sets=_read_yaml(gen_dir / "artifact_sets.yaml") or [],
            artifact_rules=_read_yaml(data_dir / "artifact_rules.yaml") or {},
            data_date=data_stamp(gen_dir / "items.yaml") or None,
            data_refreshed=gen_dir != data_dir,
        )

    def with_banners(self, extra: list[BannerSpec]) -> Catalog:
        """This catalog plus banners its game data doesn't have yet (services/news.py)."""
        if not extra:
            return self
        return replace(
            self, banners=[*self.banners, *extra], _profile_cache={}, _regions={}, _memo={}
        )

    @cached_property
    def icon_names(self) -> frozenset[str]:
        """Every icon the app shows: items, the Travelers, and each artifact set's 5 pieces.
        The icon proxy fetches only these, so visitors can't make it download anything else."""
        names = {n for i in self.items.values() for n in (i.icon, i.side_icon) if n}
        names |= {n for pair in TRAVELER_ICONS.values() for n in pair}
        for s in self.artifact_sets:
            base = (s.get("icon") or "").rsplit("_", 1)[0]
            if base:
                names |= {f"{base}_{n}" for n in range(1, 6)}
        return frozenset(names)

    @cached_property
    def by_id(self) -> dict[str, Item]:
        return {i.id: i for i in self.items.values() if i.id}

    def for_region(self, utc_offset_hours: float) -> RegionGameData:
        # One per server time zone: its banner lists are built once and only read after.
        region = self._regions.get(utc_offset_hours)
        if region is None:
            region = RegionGameData(self, timezone(timedelta(hours=utc_offset_hours)))
            self._regions[utc_offset_hours] = region
        return region


class RegionGameData:
    """Implements the engine's GameData protocol in one server's local time."""

    def __init__(self, catalog: Catalog, tz: timezone):
        self.catalog = catalog
        self.tz = tz
        self._standard: dict[str, list[StandardEntry]] = {}
        for e in catalog.standard:
            self._standard.setdefault(e.name, []).append(e)

    def local(self, t: datetime) -> datetime:
        if t.tzinfo is None:
            return t
        return t.astimezone(self.tz).replace(tzinfo=None)

    @cached_property
    def _by_type(self) -> dict[str, tuple[list[datetime], list[Banner]]]:
        grouped: dict[str, list[Banner]] = {}
        for b in self.catalog.banners:
            grouped.setdefault(b.gacha_type, []).append(
                Banner(
                    id=b.id,
                    gacha_type=b.gacha_type,
                    start=self.local(b.start),
                    end=self.local(b.end),
                    featured5=b.featured5,
                    featured4=b.featured4,
                )
            )
        out = {}
        for gacha_type, items in grouped.items():
            items.sort(key=lambda b: b.start)
            out[gacha_type] = ([b.start for b in items], items)
        return out

    def is_standard_five(self, name: str, when: datetime) -> bool:
        day = when.date()
        for e in self._standard.get(name, ()):
            if (e.since is None or day >= e.since) and (e.until is None or day < e.until):
                return True
        return False

    def banner_at(self, gacha_type: str, when: datetime) -> Banner | None:
        starts, items = self._by_type.get(gacha_type, ([], []))
        i = bisect.bisect_right(starts, when) - 1
        if i >= 0 and items[i].start <= when <= items[i].end:
            return items[i]
        return None

    def active(self, track: Track, when: datetime) -> list[Banner]:
        return [
            b
            for _, items in self._by_type.values()
            for b in items
            if b.track is track and b.start <= when <= b.end
        ]

    def banner(self, banner_id: str) -> Banner | None:
        for _, items in self._by_type.values():
            for b in items:
                if b.id == banner_id:
                    return b
        return None
