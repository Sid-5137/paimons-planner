from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


@dataclass(frozen=True)
class ImportedWish:
    """A wish record normalized from any source (API or UIGF file)."""

    id: str
    uid: str
    gacha_type: str
    time: datetime  # server-local, naive
    name: str
    item_type: str
    rank: int
    item_id: str | None = None


class SourceError(Exception):
    """An error safe to show to the user. Messages never contain secrets."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def parse_time(value: str) -> datetime:
    return datetime.strptime(value.strip(), TIME_FORMAT)
