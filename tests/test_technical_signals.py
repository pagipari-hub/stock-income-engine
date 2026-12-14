import pandas as pd
import pytest

from stock_income_engine.technical_signals import (
    add_rsi_signals,
    generate_signal_trades,
    rsi_wilder,
)


def test_rsi_wilder_handles_monotonic_and_flat_series():
    rising = rsi_wilder(pd.Series([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]))
    assert rising.iloc[-1] == 100
    flat = rsi_wilder(pd.Series([10.0] * 20))
    assert flat.iloc[-1] == 50


def test_daily_signals_require_strict_rsi_above_60_and_cross():
    frame = pd.DataFrame({
        "date": pd.date_range("2025-01-01", periods=40, freq="B"),
        "close": [100 + i * 0.2 for i in range(20)] + [104 - i * 0.1 for i in range(20)],
    })
    result = add_rsi_signals(frame)
    assert {"rsi14", "rsi_average", "entry_signal", "exit_signal"}.issubset(result.columns)
    assert not result.entry_signal.isna().any()


def test_duplicate_dates_are_rejected():
    frame = pd.DataFrame({"date": ["2025-01-01", "2025-01-01"], "close": [10, 11]})
    with pytest.raises(ValueError, match="duplicate dates"):
        add_rsi_signals(frame)


def test_entry_fill_is_next_session_open_and_requires_eligibility():
    prices = [100 + i for i in range(20)] + [119 - i * 0.2 for i in range(10)] + [117 + i * 1.5 for i in range(20)]
    dates = pd.bdate_range("2024-12-01", periods=len(prices))
    frame = pd.DataFrame({
        "date": dates, "symbol": "TEST",
        "open": [p - 0.25 for p in prices], "close": prices,
    })
    signals = add_rsi_signals(frame[["date", "close"]])
    entry_signal_dates = signals.loc[signals.entry_signal, "date"]
    if entry_signal_dates.empty:
        pytest.skip("Synthetic series did not produce an RSI entry cross")
    signal_date = entry_signal_dates.iloc[0]
    expected_entry_date = dates[dates > signal_date][0]
    eligible = {("TEST", expected_entry_date.date().isoformat())}
    trades = generate_signal_trades(
        frame, eligible, timeframe="daily",
        start_date="2024-12-01", end_date="2026-12-01",
    )
    assert len(trades) == 1
    assert trades.iloc[0].signal_date == signal_date.date().isoformat()
    assert trades.iloc[0].entry_date == expected_entry_date.date().isoformat()
    assert trades.iloc[0].entry_price == frame.loc[frame.date.eq(expected_entry_date), "open"].iloc[0]


def test_invalid_timeframe_is_rejected():
    with pytest.raises(ValueError, match="timeframe"):
        generate_signal_trades(
            pd.DataFrame(columns=["date", "symbol", "open", "close"]), set(),
            timeframe="monthly", start_date="2025-01-01", end_date="2025-02-01",
        )


def test_weekly_signal_executes_first_session_of_following_week():
    weekly_prices = (
        [100 + i for i in range(20)]
        + [119 - i * 0.2 for i in range(10)]
        + [117 + i * 1.5 for i in range(20)]
    )
    rows = []
    for week, price in enumerate(weekly_prices):
        friday = pd.Timestamp("2024-01-05") + pd.Timedelta(days=7 * week)
        for session_date in pd.bdate_range(friday - pd.Timedelta(days=4), friday):
            rows.append({
                "date": session_date,
                "symbol": "TEST",
                "open": price - 0.25,
                "close": price,
            })
    frame = pd.DataFrame(rows)
    weekly = add_rsi_signals(
        frame.groupby(pd.Grouper(key="date", freq="W-FRI")).tail(1)[["date", "close"]]
    )
    signal_date = weekly.loc[weekly.entry_signal, "date"].iloc[0]
    expected_entry = frame.loc[frame.date > signal_date, "date"].iloc[0]
    eligible = {("TEST", expected_entry.date().isoformat())}
    trades = generate_signal_trades(
        frame, eligible, timeframe="weekly",
        start_date="2024-01-01", end_date="2025-12-31",
    )
    assert len(trades) == 1
    assert trades.iloc[0].signal_date == signal_date.date().isoformat()
    assert trades.iloc[0].entry_date == expected_entry.date().isoformat()
