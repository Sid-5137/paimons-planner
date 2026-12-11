from datetime import UTC, datetime, timedelta

from app.services.balance import compute_balance

T0 = datetime(2026, 9, 3, 6, 0, tzinfo=UTC)
LOG = [(T0 + timedelta(hours=i), amount) for i, amount in enumerate([60, 60, 1600, -1600, 300])]


def test_full_history_sums_the_log():
    b = compute_balance(LOG, None, first_wish_at=T0 + timedelta(hours=5), full_history=True)
    assert (b.value, b.source, b.needs_anchor) == (420, "log", False)


def test_log_that_starts_late_needs_an_anchor():
    late = [(t + timedelta(days=30), a) for t, a in LOG]
    b = compute_balance(late, None, first_wish_at=T0, full_history=True)
    assert b.value is None and b.needs_anchor


def test_anchor_plus_changes_since():
    anchor = (5000, T0 + timedelta(hours=2, minutes=30))
    b = compute_balance(LOG, anchor, first_wish_at=None, full_history=False)
    assert b.value == 5000 - 1600 + 300 and b.source == "anchor"


def test_negative_sum_is_not_trusted():
    b = compute_balance([(T0, -160)], None, first_wish_at=T0, full_history=True)
    assert b.needs_anchor


def test_anchor_reports_the_complete_log_total_too():
    anchor = (5000, T0 + timedelta(days=1))
    b = compute_balance(LOG, anchor, first_wish_at=T0 + timedelta(hours=5), full_history=True)
    assert b.value == 5000 and b.log_total == 420


def test_complete_but_empty_log_means_zero():
    b = compute_balance([], None, first_wish_at=T0, full_history=True, log_read=True)
    assert b.value == 0 and b.source == "log"
