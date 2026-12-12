from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stock_income_engine.covered_call import run_covered_call_backtest


def _write_market_data(tmp_path: Path):
    underlying = pd.DataFrame([
        ["2026-01-02", "IOC", 100, 101, 99, 100],
        ["2026-01-29", "IOC", 100, 110, 99, 108],
        ["2026-02-02", "IOC", 109, 110, 108, 109],
        ["2026-02-26", "IOC", 109, 112, 108, 111],
    ], columns=["date", "symbol", "open", "high", "low", "close"])
    options = pd.DataFrame([
        ["2026-01-02", "IOC", "2026-01-29", "CE", 103, 2, 2.2, 1.8, 2],
        ["2026-01-02", "IOC", "2026-01-29", "CE", 105, 1, 1.2, 0.8, 1],
        ["2026-02-02", "IOC", "2026-02-26", "CE", 113, 1.5, 1.8, 1.2, 1.5],
    ], columns=["date", "symbol", "expiry", "option_type", "strike",
                "open", "high", "low", "close"])
    up, op = tmp_path / "underlying.csv", tmp_path / "options.csv"
    underlying.to_csv(up, index=False)
    options.to_csv(op, index=False)
    return up, op


def test_monthly_otm_calls_and_no_borrow_reentry(tmp_path: Path):
    up, op = _write_market_data(tmp_path)
    trades, summary = run_covered_call_backtest(
        str(up), str(op), targets=(3.0,), premium_haircut_pct=0.0
    )
    result = summary["results"][0]
    assert len(trades) == 1
    assert trades.iloc[0].call_strike == 103
    assert bool(trades.iloc[0].assigned_physical_delivery_assumed)
    assert result["assigned_calls"] == 1
    assert result["months_skipped_insufficient_cash"] == 1
    assert result["ending_cash_per_initial_share"] >= 0
    assert summary["historical_lot_sizes_available"] is False


def test_dividend_credit_only_if_ex_date_during_holding_period(tmp_path: Path):
    underlying = pd.DataFrame([
        ["2026-01-02", "IOC", 100, 101, 99, 100],
        ["2026-01-29", "IOC", 100, 102, 99, 101],
    ], columns=["date", "symbol", "open", "high", "low", "close"])
    options = pd.DataFrame([
        ["2026-01-02", "IOC", "2026-01-29", "CE", 105, 2, 2.2, 1.8, 2],
    ], columns=["date", "symbol", "expiry", "option_type", "strike",
                "open", "high", "low", "close"])
    dividends = pd.DataFrame([
        ["IOC", "2026-01-15", 3.0],
        ["IOC", "2026-01-02", 2.0],
    ], columns=["symbol", "ex_date", "dividend_per_share"])
    up, op, dp = tmp_path / "u.csv", tmp_path / "o.csv", tmp_path / "d.csv"
    underlying.to_csv(up, index=False)
    options.to_csv(op, index=False)
    dividends.to_csv(dp, index=False)

    _, summary = run_covered_call_backtest(
        str(up), str(op), targets=(3.0,), dividends_path=str(dp)
    )
    result = summary["results"][0]
    assert result["dividends_credited_per_share"] == 3.0
    assert result["dividend_data_supplied"] is True


def test_bonus_adjusts_underlying_strike_and_premium_to_current_share_basis(tmp_path: Path):
    underlying = pd.DataFrame([
        ["2026-01-02", "IOC", 100, 101, 99, 100],
        ["2026-01-29", "IOC", 100, 102, 99, 101],
        ["2026-02-02", "IOC", 50, 51, 49, 50],
        ["2026-02-26", "IOC", 50, 52, 49, 51],
    ], columns=["date", "symbol", "open", "high", "low", "close"])
    options = pd.DataFrame([
        ["2026-01-02", "IOC", "2026-01-29", "CE", 105, 2, 2.2, 1.8, 2],
        ["2026-02-02", "IOC", "2026-02-26", "CE", 53, 1, 1.2, 0.8, 1],
    ], columns=["date", "symbol", "expiry", "option_type", "strike",
                "open", "high", "low", "close"])
    actions = pd.DataFrame([
        ["IOC", "2026-02-01", 2.0],
    ], columns=["symbol", "ex_date", "share_factor"])
    up, op, ap = tmp_path / "u.csv", tmp_path / "o.csv", tmp_path / "a.csv"
    underlying.to_csv(up, index=False)
    options.to_csv(op, index=False)
    actions.to_csv(ap, index=False)

    trades, summary = run_covered_call_backtest(
        str(up), str(op), targets=(3.0,), corporate_actions_path=str(ap)
    )
    assert summary["corporate_action_adjustment_applied"] is True
    assert summary["results"][0]["initial_share_price"] == 50.0
    assert trades.iloc[0].call_strike == 52.5
    assert trades.iloc[0].call_open_mark == 1.0
