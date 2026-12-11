from datetime import date, datetime, timezone
from decimal import Decimal
import pytest

from stock_income_engine.allocation import build_portfolio_allocation
from stock_income_engine.reference_data import ReferenceRecord


CHECKED = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


def ref(key, symbol, value, scope="NSE"):
    return ReferenceRecord(
        key=key, symbol=symbol, value=str(value), unit="INR/share" if key == "spot_close" else "shares_or_percent",
        scope=scope, source_name="Test source", source_url="https://example.com/source",
        observed_at=datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc),
        effective_from=date(2026, 12, 1),
    )


def config():
    return {
        "as_of": "2026-12-10",
        "broker_scope": "TEST_BROKER_EQUITY_PLEDGE",
        "sleeve_capital": "1000000",
        "portfolio_capital": "2000000",
        "reference_max_age_days": {
            "spot_close": 3, "option_lot_size": 45, "pledge_haircut_pct": 1
        },
        "sleeves": [
            {"symbol": "IOC", "cash_reserve": {
                "option_margin_cash": "100000",
                "physical_settlement_reserve": "50000",
                "operating_buffer": "25000",
            }},
            {"symbol": "SBIN", "cash_reserve": {
                "option_margin_cash": "100000",
                "physical_settlement_reserve": "50000",
                "operating_buffer": "25000",
            }},
        ],
    }


def test_builds_two_sleeves_from_dated_references():
    records = []
    for symbol, price, lot, haircut in (
        ("IOC", "150", "1000", "20"),
        ("SBIN", "500", "750", "15"),
    ):
        records.extend([
            ref("spot_close", symbol, price),
            ref("option_lot_size", symbol, lot),
            ref("pledge_haircut_pct", symbol, haircut, "TEST_BROKER_EQUITY_PLEDGE"),
        ])
    result = build_portfolio_allocation(config(), records, checked_at=CHECKED)
    assert result.total_cash_reserve == Decimal("350000")
    assert result.total_share_cost == Decimal("1650000")
    assert result.sleeves[0].covered_lots == 5
    assert result.sleeves[1].covered_lots == 1
    assert result.sleeves[0].pledged_collateral_after_haircut == Decimal("660000")


def test_blocks_when_broker_not_selected():
    cfg = config()
    cfg["broker_scope"] = None
    with pytest.raises(LookupError, match="Select a broker"):
        build_portfolio_allocation(cfg, [], checked_at=CHECKED)


def test_blocks_when_reserve_is_not_explicit():
    cfg = config()
    cfg["sleeves"][0]["cash_reserve"]["physical_settlement_reserve"] = None
    with pytest.raises(LookupError, match="cash reserve"):
        build_portfolio_allocation(cfg, [], checked_at=CHECKED)


def test_blocks_missing_reference_instead_of_guessing():
    records = [ref("spot_close", "IOC", "150")]
    with pytest.raises(LookupError, match="option_lot_size"):
        build_portfolio_allocation(config(), records, checked_at=CHECKED)


def test_portfolio_cap_must_equal_sleeve_caps():
    cfg = config()
    cfg["portfolio_capital"] = "3000000"
    with pytest.raises(ValueError, match="sum of all sleeve caps"):
        build_portfolio_allocation(cfg, [], checked_at=CHECKED)
