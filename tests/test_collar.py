from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stock_income_engine.collar import CollarPosition, monthly_target_amount, settle_collar


def position(**overrides):
    values = dict(
        symbol="IOC",
        shares=1500,
        share_entry_price=100.0,
        call_strike=105.0,
        call_premium_per_share=2.0,
        put_strike=95.0,
        put_premium_per_share=1.0,
        call_contract_shares=750,
        put_contract_shares=750,
        allocated_equity=150000.0,
        charges=100.0,
    )
    values.update(overrides)
    return CollarPosition(**values)


def test_collar_downside_put_delivers_shares_at_put_strike_without_repurchase():
    result = settle_collar(position(), 80.0)
    assert result.put_exercised is True
    assert result.call_assigned is False
    assert result.shares_after_settlement == 0
    assert result.share_delivery_price == 95.0
    assert result.ownership_status == "DELIVERED_BY_PUT"
    assert result.automatic_repurchase is False
    assert result.total_pnl == pytest.approx(-6100.0)


def test_collar_flat_region_retains_shares_and_counts_net_premium_once():
    result = settle_collar(position(), 100.0)
    assert result.shares_after_settlement == 1500
    assert result.ownership_status == "RETAINED"
    assert result.net_option_income_yield_pct == pytest.approx(0.9333333333)
    assert result.total_pnl == pytest.approx(1400.0)


def test_collar_rally_caps_share_exit_at_call_strike():
    result = settle_collar(position(), 130.0)
    assert result.call_assigned is True
    assert result.put_exercised is False
    assert result.shares_after_settlement == 0
    assert result.share_delivery_price == 105.0
    assert result.ownership_status == "DELIVERED_BY_CALL"
    assert result.total_pnl == pytest.approx(8900.0)


def test_rejects_uncovered_or_mismatched_option_quantities():
    with pytest.raises(ValueError, match="integer number"):
        settle_collar(position(shares=1400), 100.0)
    with pytest.raises(ValueError, match="must match"):
        settle_collar(position(put_contract_shares=500), 100.0)


def test_rejects_inverted_put_call_strikes():
    with pytest.raises(ValueError, match="below"):
        settle_collar(position(put_strike=106.0), 100.0)


def test_monthly_target_is_a_calculation_not_a_trade_signal():
    assert monthly_target_amount(150000, 1.2) == pytest.approx(1800.0)
    with pytest.raises(ValueError):
        monthly_target_amount(0, 1.2)
