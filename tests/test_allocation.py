from datetime import date, datetime, timezone
from decimal import Decimal
import pytest

from stock_income_engine.allocation import build_portfolio_allocation
from stock_income_engine.reference_data import ReferenceRecord


CHECKED = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


def ref(key, symbol, value, scope="NSE"):
    return ReferenceRecord(
        key=key, symbol=symbol, value=str(value), unit="INR/share" if key == "spot_close" else "percent_or_category",
        scope=scope, source_name="Test source", source_url="https://example.com/source",
        observed_at=datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc),
        effective_from=date(2026, 12, 1),
    )


def config():
    return {
        "as_of": "2026-12-10",
        "option_expiry": "2027-01-25",
        "broker_scope": "ANGEL_ONE",
        "sleeve_capital": "1000000",
        "portfolio_capital": "2000000",
        "reference_max_age_days": {
            "spot_close": 3,
            "option_lot_size": 45,
            "angel_scrip_category": 1,
            "exchange_var_pct": 1,
            "angel_var_pct": 1,
        },
        "sleeves": [
            {"symbol": "IOC", "pledged_shares": 500, "cash_reserve": {
                "option_margin_cash": "100000",
                "physical_settlement_reserve": "50000",
                "operating_buffer": "25000",
            }},
            {"symbol": "SBIN", "pledged_shares": 150, "cash_reserve": {
                "option_margin_cash": "100000",
                "physical_settlement_reserve": "50000",
                "operating_buffer": "25000",
            }},
        ],
    }


def full_records():
    records = []
    for symbol, price, lot, category, exchange_var, angel_var in (
        ("IOC", "150", "1000", "GOOD", "12", "15"),
        ("SBIN", "500", "750", "AVERAGE", "12", "15"),
    ):
        records.extend([
            ref("spot_close", symbol, price),
            ref("option_lot_size", symbol, lot, "NSE_FO:2027-01-25"),
            ref("angel_scrip_category", symbol, category, "ANGEL_ONE"),
            ref("exchange_var_pct", symbol, exchange_var),
            ref("angel_var_pct", symbol, angel_var, "ANGEL_ONE"),
        ])
    return records


def test_builds_two_sleeves_using_angel_one_policy():
    result = build_portfolio_allocation(config(), full_records(), checked_at=CHECKED)
    assert result.total_cash_reserve == Decimal("350000")
    assert result.total_share_cost == Decimal("1650000")
    assert result.sleeves[0].covered_lots == 5
    assert result.sleeves[1].covered_lots == 2
    # IOC Good: max(12%, 15%) = 15%; SBIN Average: max(50%, 12%, 15%) = 50%.
    assert result.sleeves[0].pledged_collateral_after_haircut == Decimal("63750")
    assert result.sleeves[1].pledged_collateral_after_haircut == Decimal("37500")
    assert result.sleeves[0].free_delivery_shares == 5000
    assert result.sleeves[1].free_delivery_shares == 1500


def test_blocks_when_broker_scope_is_not_angel_one():
    cfg = config()
    cfg["broker_scope"] = "OTHER_BROKER"
    with pytest.raises(LookupError, match="ANGEL_ONE"):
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


def test_blocks_poor_category_scrip():
    records = full_records()
    records = [
        ref("angel_scrip_category", "IOC", "POOR", "ANGEL_ONE")
        if item.key == "angel_scrip_category" and item.symbol == "IOC" else item
        for item in records
    ]
    with pytest.raises(LookupError, match="Poor-category"):
        build_portfolio_allocation(config(), records, checked_at=CHECKED)


def test_portfolio_cap_must_equal_sleeve_caps():
    cfg = config()
    cfg["portfolio_capital"] = "3000000"
    with pytest.raises(ValueError, match="sum of all sleeve caps"):
        build_portfolio_allocation(cfg, [], checked_at=CHECKED)


def test_blocks_when_option_expiry_is_missing():
    cfg = config()
    cfg["option_expiry"] = None
    with pytest.raises(LookupError, match="exact option_expiry"):
        build_portfolio_allocation(cfg, [], checked_at=CHECKED)


def test_blocks_when_pledge_quantity_is_not_explicit():
    cfg = config()
    cfg["sleeves"][0]["pledged_shares"] = None
    with pytest.raises(LookupError, match="pledged_shares must be explicit"):
        build_portfolio_allocation(cfg, full_records(), checked_at=CHECKED)
