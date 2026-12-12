from datetime import date, datetime, timezone
from decimal import Decimal
import pytest

from stock_income_engine.reference_data import ReferenceRecord
from stock_income_engine.research import build_research_allocation


NOW = datetime(2026, 12, 11, 21, 0, tzinfo=timezone.utc)


def price(symbol, value):
    return ReferenceRecord(
        key="spot_close", symbol=symbol, value=value, unit="INR/share",
        scope="NSE", source_name="NSE close", source_url="https://www.nseindia.com/",
        observed_at=datetime(2026, 12, 11, 16, 0, tzinfo=timezone.utc),
        effective_from=date(2026, 12, 10),
    )


def test_research_allocation_is_cap_bounded_and_not_broker_approval():
    result = build_research_allocation(
        symbols=["HDFCBANK", "RELIANCE", "IOC", "SBIN"],
        records=[
            price("HDFCBANK", "854.00"), price("RELIANCE", "1278.80"),
            price("IOC", "145.87"), price("SBIN", "1130.50"),
        ],
        as_of=date(2026, 12, 10), checked_at=NOW,
    )
    assert [x.maximum_shares for x in result.sleeves] == [1170, 781, 6855, 884]
    assert all(x.share_cost <= Decimal("1000000") for x in result.sleeves)
    assert all(x.pledge_eligibility.startswith("UNVERIFIED") for x in result.sleeves)
    assert all(x.option_coverage.startswith("NOT CALCULATED") for x in result.sleeves)
    assert result.total_capital == Decimal("4000000")
    assert result.sleeves[0].theoretical_collateral_if_all_shares_pledged == Decimal("748335.0000")


def test_explicit_reserve_reduces_maximum_share_count():
    result = build_research_allocation(
        symbols=["IOC"], records=[price("IOC", "145.87")],
        as_of=date(2026, 12, 10), checked_at=NOW,
        assumed_cash_reserve=Decimal("200000"),
    )
    assert result.sleeves[0].share_budget == Decimal("800000")
    assert result.sleeves[0].maximum_shares == 5484


def test_rejects_invalid_reserve_or_haircut():
    args = dict(symbols=["IOC"], records=[price("IOC", "145.87")],
                as_of=date(2026, 12, 10), checked_at=NOW)
    with pytest.raises(ValueError):
        build_research_allocation(**args, assumed_cash_reserve=Decimal("-1"))
    with pytest.raises(ValueError):
        build_research_allocation(**args, planning_haircut_pct=Decimal("100"))
