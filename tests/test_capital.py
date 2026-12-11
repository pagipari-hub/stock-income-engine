from decimal import Decimal
import pytest

from stock_income_engine.capital import ReserveInputs, SleeveInputs, allocate_sleeve


def test_allocation_respects_cap_and_keeps_cash_distinct():
    result = allocate_sleeve(SleeveInputs(
        symbol="IOC",
        capital_cap=Decimal("1000000"),
        reference_price=Decimal("150"),
        option_lot_size=1000,
        pledge_haircut_pct=Decimal("20"),
        reserve=ReserveInputs(
            option_margin_cash=Decimal("100000"),
            physical_settlement_reserve=Decimal("50000"),
            operating_buffer=Decimal("25000"),
        ),
        pledged_shares=500,
    ))
    assert result.cash_reserve == Decimal("175000")
    assert result.share_budget == Decimal("825000")
    assert result.shares == 5500
    assert result.share_cost == Decimal("825000")
    assert result.pledged_shares == 500
    assert result.free_delivery_shares == 5000
    assert result.covered_lots == 5
    assert result.covered_shares == 5000
    assert result.pledged_collateral_after_haircut == Decimal("60000")
    assert result.cash_reserve + result.share_cost <= Decimal("1000000")


def test_reserve_cannot_exceed_cap():
    with pytest.raises(ValueError):
        allocate_sleeve(SleeveInputs(
            symbol="SBIN", capital_cap=Decimal("1000000"),
            reference_price=Decimal("100"), option_lot_size=1000,
            pledge_haircut_pct=Decimal("20"),
            reserve=ReserveInputs(option_margin_cash=Decimal("1000001")),
        ))


def test_negative_reserve_rejected():
    with pytest.raises(ValueError):
        allocate_sleeve(SleeveInputs(
            symbol="HDFCBANK", capital_cap=Decimal("1000000"),
            reference_price=Decimal("100"), option_lot_size=100,
            pledge_haircut_pct=Decimal("20"),
            reserve=ReserveInputs(operating_buffer=Decimal("-1")),
        ))


def test_invalid_haircut_rejected():
    with pytest.raises(ValueError):
        allocate_sleeve(SleeveInputs(
            symbol="RELIANCE", capital_cap=Decimal("1000000"),
            reference_price=Decimal("100"), option_lot_size=250,
            pledge_haircut_pct=Decimal("100"), reserve=ReserveInputs(),
        ))


def test_pledged_shares_cannot_also_cover_delivery():
    result = allocate_sleeve(SleeveInputs(
        symbol="IOC", capital_cap=Decimal("1000000"),
        reference_price=Decimal("150"), option_lot_size=1000,
        pledge_haircut_pct=Decimal("20"), reserve=ReserveInputs(),
        pledged_shares=5000,
    ))
    assert result.pledged_collateral_after_haircut == Decimal("600000")
    assert result.free_delivery_shares == 1666
    assert result.covered_lots == 1
    assert result.covered_shares == 1000


def test_pledge_quantity_cannot_exceed_owned_shares():
    with pytest.raises(ValueError, match="cannot exceed"):
        allocate_sleeve(SleeveInputs(
            symbol="IOC", capital_cap=Decimal("1000000"),
            reference_price=Decimal("150"), option_lot_size=1000,
            pledge_haircut_pct=Decimal("20"), reserve=ReserveInputs(),
            pledged_shares=7000,
        ))
