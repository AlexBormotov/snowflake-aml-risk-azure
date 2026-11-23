"""The TTL warning `make demo` prints before each step."""

from datetime import UTC, datetime, timedelta

from scripts.demo import ttl_warning

NOW = datetime(2026, 11, 23, 10, 0, tzinfo=UTC)


def test_warns_with_9_minutes_left_and_names_make_extend():
    warning = ttl_warning(NOW + timedelta(minutes=9), NOW)
    assert warning is not None
    assert "make extend" in warning


def test_stays_quiet_with_11_minutes_left():
    assert ttl_warning(NOW + timedelta(minutes=11), NOW) is None
