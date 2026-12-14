"""No-lookahead daily and weekly RSI signal scheduling for NSE stock research.

Signals are confirmed on completed bars and executed on the next available
trading session's open. This module produces stock trade windows only; it does
not simulate option contracts or portfolio accounting.
"""
from __future__ import annotations

import pandas as pd


def rsi_wilder(close: pd.Series, period: int = 14) -> pd.Series:
    if period < 1:
        raise ValueError("period must be positive")
    values = pd.to_numeric(close, errors="coerce")
    delta = values.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, float("nan"))
    result = 100 - 100 / (1 + rs)
    result = result.mask((avg_loss == 0) & (avg_gain > 0), 100)
    result = result.mask((avg_gain == 0) & (avg_loss > 0), 0)
    result = result.mask((avg_gain == 0) & (avg_loss == 0), 50)
    return result


def add_rsi_signals(frame: pd.DataFrame, *, period: int = 14, average_period: int = 9) -> pd.DataFrame:
    if not {"date", "close"}.issubset(frame.columns):
        raise ValueError("frame requires date and close columns")
    result = frame.copy()
    result["date"] = pd.to_datetime(result["date"], errors="coerce").dt.normalize()
    result["close"] = pd.to_numeric(result["close"], errors="coerce")
    result = result.dropna(subset=["date", "close"]).sort_values("date")
    if result.date.duplicated().any():
        raise ValueError("duplicate dates are not allowed")
    result["rsi14"] = rsi_wilder(result["close"], period)
    result["rsi_average"] = result["rsi14"].rolling(average_period, min_periods=average_period).mean()
    result["entry_signal"] = (
        result["rsi14"].gt(result["rsi_average"])
        & result["rsi14"].shift(1).le(result["rsi_average"].shift(1))
        & result["rsi14"].gt(60)
    )
    result["exit_signal"] = (
        result["rsi14"].lt(65) & result["rsi14"].shift(1).ge(65)
    )
    return result.reset_index(drop=True)


def _first_session_after(sessions: pd.Series, signal_date: pd.Timestamp) -> int | None:
    dates = pd.DatetimeIndex(pd.to_datetime(sessions))
    position = int(dates.searchsorted(pd.Timestamp(signal_date).normalize(), side="right"))
    return position if position < len(dates) else None


def _weekly_bars(frame: pd.DataFrame, *, period: int = 14, average_period: int = 9) -> pd.DataFrame:
    daily = frame.set_index("date")
    weekly = daily["close"].resample("W-FRI").last().dropna().rename("close").to_frame().reset_index()
    return add_rsi_signals(weekly, period=period, average_period=average_period)


def generate_signal_trades(
    underlying: pd.DataFrame,
    eligible: set[tuple[str, str]],
    *,
    timeframe: str,
    start_date: str | pd.Timestamp,
    end_date: str | pd.Timestamp,
) -> pd.DataFrame:
    """Return one-position-at-a-time stock trade windows for daily or weekly RSI.

    eligible contains (UPPERCASE_SYMBOL, YYYY-MM-DD) pairs with a listed
    stock option on the actual share-entry execution date.
    """
    if timeframe not in {"daily", "weekly"}:
        raise ValueError("timeframe must be 'daily' or 'weekly'")
    required = {"date", "symbol", "open", "close"}
    missing = required - set(underlying.columns)
    if missing:
        raise ValueError(f"underlying missing columns: {sorted(missing)}")
    start = pd.Timestamp(start_date).normalize()
    end = pd.Timestamp(end_date).normalize()
    if end < start:
        raise ValueError("end_date must not precede start_date")

    data = underlying.copy()
    data["date"] = pd.to_datetime(data["date"], errors="coerce").dt.normalize()
    data["symbol"] = data["symbol"].astype(str).str.strip().str.upper()
    data["open"] = pd.to_numeric(data["open"], errors="coerce")
    data["close"] = pd.to_numeric(data["close"], errors="coerce")
    data = data.dropna(subset=["date", "symbol", "open", "close"])
    data = data.sort_values(["symbol", "date"])
    if data.duplicated(["symbol", "date"]).any():
        raise ValueError("duplicate underlying symbol/date rows are not allowed")

    trades: list[dict] = []
    for symbol, daily in data.groupby("symbol", sort=True):
        daily = daily.reset_index(drop=True)
        bars = (
            add_rsi_signals(daily[["date", "close"]])
            if timeframe == "daily"
            else _weekly_bars(daily[["date", "close"]])
        )
        i = 0
        while i < len(bars):
            signal = bars.iloc[i]
            if not bool(signal.entry_signal):
                i += 1
                continue
            entry_index = _first_session_after(daily.date, signal.date)
            if entry_index is None:
                i += 1
                continue
            entry_row = daily.iloc[entry_index]
            entry_date = pd.Timestamp(entry_row.date)
            if not (start <= entry_date <= end):
                i += 1
                continue
            entry_key = (symbol, entry_date.date().isoformat())
            if entry_key not in eligible or float(entry_row.open) <= 0:
                i += 1
                continue

            exit_signal_index = None
            exit_index = None
            for j in range(i + 1, len(bars)):
                if not bool(bars.iloc[j].exit_signal):
                    continue
                candidate = _first_session_after(daily.date, bars.iloc[j].date)
                if candidate is not None and candidate > entry_index:
                    exit_signal_index = j
                    exit_index = candidate
                    break

            common = {
                "symbol": symbol, "timeframe": timeframe,
                "signal_date": pd.Timestamp(signal.date).date().isoformat(),
                "entry_date": entry_date.date().isoformat(),
                "entry_price": float(entry_row.open),
                "entry_rsi": float(signal.rsi14),
                "entry_rsi_average": float(signal.rsi_average),
            }
            if exit_index is None:
                trades.append({
                    **common, "exit_signal_date": None, "exit_date": None, "exit_price": None,
                    "holding_sessions": int(len(daily) - 1 - entry_index),
                    "status": "open_at_end_of_data",
                })
                break

            exit_row = daily.iloc[exit_index]
            if float(exit_row.open) <= 0:
                trades.append({
                    **common,
                    "exit_signal_date": pd.Timestamp(bars.iloc[exit_signal_index].date).date().isoformat(),
                    "exit_date": None, "exit_price": None,
                    "holding_sessions": int(exit_index - entry_index),
                    "status": "unexecutable_stock_exit_open",
                })
            else:
                trades.append({
                    **common,
                    "exit_signal_date": pd.Timestamp(bars.iloc[exit_signal_index].date).date().isoformat(),
                    "exit_date": pd.Timestamp(exit_row.date).date().isoformat(),
                    "exit_price": float(exit_row.open),
                    "holding_sessions": int(exit_index - entry_index),
                    "status": "closed",
                })
            i = exit_signal_index + 1

    return pd.DataFrame(trades)
