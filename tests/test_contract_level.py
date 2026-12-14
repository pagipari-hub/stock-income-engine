from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stock_income_engine.contract_level import run_contract_level_backtest


def test_contract_level_uses_whole_lots_and_never_borrows(tmp_path: Path):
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
    lots = pd.DataFrame([
        ["2026-01-02", "IOC", "2026-01-29", 10],
        ["2026-02-02", "IOC", "2026-02-26", 10],
    ], columns=["trade_date", "symbol", "expiry", "lot_size"])
    up, op, lp = tmp_path / "u.csv", tmp_path / "o.csv", tmp_path / "lots.csv"
    underlying.to_csv(up, index=False)
    options.to_csv(op, index=False)
    lots.to_csv(lp, index=False)

    trades, summary = run_contract_level_backtest(
        str(up), str(op), str(lp), capital_per_stock=2000,
        targets=(3.0,), premium_haircut_pct=0.0,
        repurchase_after_assignment=True
    )
    result = next(x for x in summary["results"] if x["symbol"] == "IOC")
    assert len(trades) == 2
    assert result["initial_lots"] == 2
    assert result["initial_shares"] == 20
    assert result["assigned_contracts"] == 2
    assert result["ending_shares"] == 10
    assert result["ending_cash"] >= 0
    assert result["covered_call_total_return_pct"] == 6.75
    assert result["buy_hold_total_return_pct"] == 11.0



def test_contract_level_does_not_repurchase_after_assignment_by_default(tmp_path: Path):
    underlying = pd.DataFrame([
        ["2026-01-02", "IOC", 100, 101, 99, 100],
        ["2026-01-29", "IOC", 100, 110, 99, 108],
        ["2026-02-02", "IOC", 109, 110, 108, 109],
        ["2026-02-26", "IOC", 109, 112, 108, 111],
    ], columns=["date", "symbol", "open", "high", "low", "close"])
    options = pd.DataFrame([
        ["2026-01-02", "IOC", "2026-01-29", "CE", 103, 2, 2.2, 1.8, 2],
        ["2026-02-02", "IOC", "2026-02-26", "CE", 113, 1.5, 1.8, 1.2, 1.5],
    ], columns=["date", "symbol", "expiry", "option_type", "strike",
                "open", "high", "low", "close"])
    lots = pd.DataFrame([
        ["2026-01-02", "IOC", "2026-01-29", 10],
        ["2026-02-02", "IOC", "2026-02-26", 10],
    ], columns=["trade_date", "symbol", "expiry", "lot_size"])
    up, op, lp = tmp_path / "u.csv", tmp_path / "o.csv", tmp_path / "lots.csv"
    underlying.to_csv(up, index=False)
    options.to_csv(op, index=False)
    lots.to_csv(lp, index=False)

    trades, summary = run_contract_level_backtest(
        str(up), str(op), str(lp), capital_per_stock=2000,
        targets=(3.0,), premium_haircut_pct=0.0
    )
    result = next(x for x in summary["results"] if x["symbol"] == "IOC")
    assert len(trades) == 1
    assert result["assigned_contracts"] == 2
    assert result["ending_shares"] == 0
    assert summary["repurchase_after_assignment"] is False
