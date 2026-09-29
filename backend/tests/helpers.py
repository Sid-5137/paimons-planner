"""Builders for hand-written wish sequences."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.pity.engine import Banner, Wish

STANDARD_FIVES = ("Diluc", "Jean", "Keqing", "Mona", "Qiqi")
STANDARD_WEAPONS = ("Skyward Harp", "Wolf's Gravestone", "Aquila Favonia")


class FakeGame:
    """Standard pool with optional join dates, plus a fixed banner list."""

    def __init__(
        self,
        standard: tuple[str, ...] = STANDARD_FIVES + STANDARD_WEAPONS,
        joined: dict[str, datetime] | None = None,
        banners: tuple[Banner, ...] = (),
    ):
        self.standard = set(standard)
        self.joined = joined or {}
        self.banners = banners

    def is_standard_five(self, name: str, when: datetime) -> bool:
        if name in self.standard:
            return True
        since = self.joined.get(name)
        return since is not None and when >= since

    def banner_at(self, gacha_type: str, when: datetime) -> Banner | None:
        for b in self.banners:
            if b.gacha_type == gacha_type and b.start <= when <= b.end:
                return b
        return None


class Seq:
    """Appends pulls with increasing ids, one minute apart."""

    def __init__(self, gacha_type: str = "301", start: datetime = datetime(2026, 1, 1)):
        self.gacha_type = gacha_type
        self.time = start
        self.next_id = 1_700_000_000_000_000_000
        self.wishes: list[Wish] = []

    def _add(self, name: str, item_type: str, rank: int, gacha_type: str | None) -> Seq:
        self.wishes.append(
            Wish(
                id=str(self.next_id),
                gacha_type=gacha_type or self.gacha_type,
                time=self.time,
                name=name,
                item_type=item_type,
                rank=rank,
            )
        )
        self.next_id += 1
        self.time += timedelta(minutes=1)
        return self

    def threes(self, n: int, gacha_type: str | None = None) -> Seq:
        for _ in range(n):
            self._add("Cool Steel", "Weapon", 3, gacha_type)
        return self

    def four(self, name: str = "Bennett", gacha_type: str | None = None) -> Seq:
        return self._add(name, "Character", 4, gacha_type)

    def five(self, name: str, item_type: str = "Character", gacha_type: str | None = None) -> Seq:
        return self._add(name, item_type, 5, gacha_type)

    def at(self, when: datetime) -> Seq:
        self.time = when
        return self
