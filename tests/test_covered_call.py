from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stock_income_engine.covered_call import run_covered_call_backtest


def test_monthly_otm_calls_and_physical_assignment(tmp_path: Path):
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
    up = tmp_path / "underlying.csv"
    op = tmp_path / "options.csv"
    underlying.to_csv(up, index=False)
    options.to_csv(op, index=False)

    trades, summary = run_covered_call_backtest(
        str(up), str(op), targets=(3.0,), premium_haircut_pct=0.0
    )
    assert len(trades) == 2
    assert trades.iloc[0].call_strike == 103
    assert bool(trades.iloc[0].assigned_physical_delivery_assumed)
    assert summary["historical_lot_sizes_available"] is False
    assert summary["results"][0]["assigned_calls"] == 1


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
