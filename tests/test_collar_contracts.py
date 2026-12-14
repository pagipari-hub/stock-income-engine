from pathlib import Path
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stock_income_engine.collar_contracts import select_collar_contracts


def chain():
    return pd.DataFrame([
        ["2026-01-02", "IOC", "2026-01-29", "CE", 103, 2.0],
        ["2026-01-02", "IOC", "2026-01-29", "CE", 105, 1.5],
        ["2026-01-02", "IOC", "2026-01-29", "PE", 97, 1.2],
        ["2026-01-02", "IOC", "2026-01-29", "PE", 95, 0.9],
        # Wrong date and expiry must never be selected.
        ["2026-01-03", "IOC", "2026-01-29", "CE", 103, 9.0],
        ["2026-01-02", "IOC", "2026-02-26", "PE", 97, 9.0],
    ], columns=["date", "symbol", "expiry", "option_type", "strike", "open"])


def test_selects_nearest_eligible_call_and_put_from_exact_chain():
    result = select_collar_contracts(
        chain(), symbol="IOC", trade_date="2026-01-02", expiry="2026-01-29",
        spot=100, lot_size=10, shares=20, call_otm_pct=3, put_otm_pct=3,
        premium_haircut_pct=5,
    )
    assert result.call_strike == 103
    assert result.put_strike == 97
    assert result.lots == 2
    assert result.covered_shares == 20
    assert result.call_credit_per_share_after_haircut == pytest.approx(1.9)
    assert result.put_debit_per_share_after_haircut == pytest.approx(1.26)


def test_rejects_partial_lot_coverage():
    with pytest.raises(ValueError, match="integer number"):
        select_collar_contracts(
            chain(), symbol="IOC", trade_date="2026-01-02", expiry="2026-01-29",
            spot=100, lot_size=10, shares=19, call_otm_pct=3, put_otm_pct=3,
        )


def test_rejects_missing_put_in_exact_expiry():
    data = chain()
    data = data[~data.option_type.eq("PE")]
    with pytest.raises(ValueError, match="protective put"):
        select_collar_contracts(
            data, symbol="IOC", trade_date="2026-01-02", expiry="2026-01-29",
            spot=100, lot_size=10, shares=20, call_otm_pct=3, put_otm_pct=3,
        )


def test_rejects_ambiguous_duplicate_contract():
    data = pd.concat([chain(), chain().iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate"):
        select_collar_contracts(
            data, symbol="IOC", trade_date="2026-01-02", expiry="2026-01-29",
            spot=100, lot_size=10, shares=20, call_otm_pct=3, put_otm_pct=3,
        )


def test_rejects_expiry_on_or_before_trade_date():
    with pytest.raises(ValueError, match="after the trade date"):
        select_collar_contracts(
            chain(), symbol="IOC", trade_date="2026-01-29", expiry="2026-01-29",
            spot=100, lot_size=10, shares=20, call_otm_pct=3, put_otm_pct=3,
        )
