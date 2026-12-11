"""Projected version schedule. Genshin versions run 42 days, each split into two banner phases.

These are projections from the last known version start, never leaks: the characters on
future banners are unknown until HoYoverse announces them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

VERSION_DAYS = 42
PHASE_ONE_DAYS = 21


@dataclass(frozen=True)
class ProjectedVersion:
    version: str
    phase1_start: datetime
    phase2_start: datetime
    end: datetime


LAST_MINOR = 8  # most major versions ended at .8 (only names depend on this, not dates)


def next_version_name(version: str) -> str:
    major, _, minor = version.partition(".")
    if int(minor or 0) >= LAST_MINOR:
        return f"{int(major) + 1}.0"
    return f"{major}.{int(minor or 0) + 1}"


def project_versions(
    latest_version: str,
    latest_start: datetime,
    count: int = 4,
    phase2_after: timedelta = timedelta(days=PHASE_ONE_DAYS),
) -> list[ProjectedVersion]:
    """The `count` versions after `latest_version`, which started at `latest_start`.

    `phase2_after` is how long after a version's start its second phase opens; pass the value
    measured on the latest real version (phase 2 opens at 18:00 server time).
    """
    out = []
    version, start = latest_version, latest_start
    for _ in range(count):
        version = next_version_name(version)
        start = start + timedelta(days=VERSION_DAYS)
        out.append(
            ProjectedVersion(
                version=version,
                phase1_start=start,
                phase2_start=start + phase2_after,
                end=start + timedelta(days=VERSION_DAYS),
            )
        )
    return out
