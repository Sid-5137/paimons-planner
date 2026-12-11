"""Currency balances from the in-game transaction log.

HoYoverse never exposes the current balance. Two ways to get it anyway:
- the log reaches back to the account's first days → balance = sum of every change;
- the player tells us a balance once → balance = that + every change logged since.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.storage.models import as_utc

# If the oldest log entry is this much younger than the first wish, the log has gaps.
MAX_LOG_START_GAP = timedelta(days=2)


@dataclass
class Balance:
    value: int | None
    source: str | None  # "log" | "anchor" | None
    as_of: datetime | None
    entries: int
    earliest: datetime | None
    needs_anchor: bool
    note: str
    log_total: int | None = None  # sum of a complete log, even when an anchor is in use


def compute_balance(
    entries: list[tuple[datetime, int]],
    anchor: tuple[int, datetime] | None,
    first_wish_at: datetime | None,
    full_history: bool,
    log_read: bool = False,
) -> Balance:
    """`log_read`: the transaction logs have been read, so no entries means there are none
    (otherwise an empty log only means nobody has looked)."""
    entries = [(as_utc(t), a) for t, a in entries]
    earliest = min((t for t, _ in entries), default=None)
    latest = max((t for t, _ in entries), default=None)
    starts_early = (
        earliest is not None
        and first_wish_at is not None
        and earliest <= as_utc(first_wish_at) + MAX_LOG_START_GAP
    )
    complete = full_history and (starts_early or (log_read and not entries))
    total = sum(a for _, a in entries)
    log_total = total if complete and total >= 0 else None
    if anchor is not None:
        balance, at = anchor[0], as_utc(anchor[1])
        since = sum(a for t, a in entries if t > at)
        value = balance + since
        return Balance(
            value=value,
            source="anchor",
            as_of=max(at, latest) if latest else at,
            entries=len(entries),
            earliest=earliest,
            needs_anchor=False,
            note=f"What you entered ({balance:,}) plus {since:+,} from your log since then.",
            log_total=log_total,
        )
    if log_total is not None:
        return Balance(
            value=log_total,
            source="log",
            as_of=latest,
            entries=len(entries),
            earliest=earliest,
            needs_anchor=False,
            note="Added up from every change since your account started.",
            log_total=log_total,
        )
    return Balance(
        value=None,
        source=None,
        as_of=latest,
        entries=len(entries),
        earliest=earliest,
        needs_anchor=True,
        note="Your log doesn't reach back to the start of your account. Enter your balance "
        "once and we'll keep it up to date from then on.",
    )
