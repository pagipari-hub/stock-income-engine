from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest

from stock_income_engine.reference_data import ReferenceRecord, select_reference


NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


def record(**overrides):
    values = dict(
        key="option_lot_size",
        symbol="IOC",
        value="6000",
        unit="shares_per_lot",
        scope="NSE",
        source_name="NSE permitted lot size file",
        source_url="https://www.nseindia.com/",
        observed_at=NOW - timedelta(hours=1),
        effective_from=date(2026, 12, 1),
    )
    values.update(overrides)
    return ReferenceRecord(**values)


def test_selects_single_valid_record_and_parses_decimal():
    selected = select_reference(
        [record()], key="option_lot_size", symbol="IOC", scope="NSE",
        as_of=date(2026, 12, 11), checked_at=NOW, max_age_days=2,
    )
    assert selected.numeric_value() == Decimal("6000")


def test_rejects_missing_or_expired_reference():
    with pytest.raises(LookupError):
        select_reference(
            [record(effective_to=date(2026, 12, 5))],
            key="option_lot_size", symbol="IOC", scope="NSE",
            as_of=date(2026, 12, 11), checked_at=NOW,
        )


def test_rejects_ambiguous_overlapping_records():
    with pytest.raises(LookupError, match="Ambiguous"):
        select_reference(
            [record(), record(value="7000")],
            key="option_lot_size", symbol="IOC", scope="NSE",
            as_of=date(2026, 12, 11), checked_at=NOW,
        )


def test_rejects_stale_reference():
    with pytest.raises(LookupError, match="Stale"):
        select_reference(
            [record(observed_at=NOW - timedelta(days=5))],
            key="option_lot_size", symbol="IOC", scope="NSE",
            as_of=date(2026, 12, 11), checked_at=NOW, max_age_days=2,
        )


def test_requires_provenance_and_timezone():
    with pytest.raises(ValueError, match="HTTPS"):
        record(source_url="http://example.com")
    with pytest.raises(ValueError, match="timezone-aware"):
        record(observed_at=datetime(2026, 12, 11))
