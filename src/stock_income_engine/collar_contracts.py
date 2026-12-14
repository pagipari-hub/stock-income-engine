"""Historical NSE option-chain selection for fully covered same-expiry collars.

This selector uses only rows from the supplied trade date and expiry. It is
an OHLC-open research proxy, not an executable bid/ask fill model.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class CollarContractSelection:
    symbol: str
    trade_date: str
    expiry: str
    spot: float
    lot_size: int
    lots: int
    covered_shares: int
    call_strike: float
    call_open_mark: float
    put_strike: float
    put_open_mark: float
    call_otm_pct_actual: float
    put_otm_pct_actual: float
    premium_haircut_pct: float
    call_credit_per_share_after_haircut: float
    put_debit_per_share_after_haircut: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def select_collar_contracts(
    chain: pd.DataFrame,
    *,
    symbol: str,
    trade_date: str | pd.Timestamp,
    expiry: str | pd.Timestamp,
    spot: float,
    lot_size: int,
    shares: int,
    call_otm_pct: float,
    put_otm_pct: float,
    premium_haircut_pct: float = 5.0,
) -> CollarContractSelection:
    """Select nearest listed OTM call and put from one exact historical chain.

    Calls are selected at/above spot*(1+call_otm_pct); puts at/below
    spot*(1-put_otm_pct). Both contracts must exist on the exact date/expiry,
    have positive open marks, and use the same expiry-specific lot quantity.
    Shares must cover an integer number of complete lots.
    """
    if spot <= 0 or lot_size <= 0 or shares <= 0:
        raise ValueError("spot, lot_size and shares must be positive")
    if shares % lot_size:
        raise ValueError("shares must cover an integer number of complete lots")
    if call_otm_pct < 0 or put_otm_pct < 0:
        raise ValueError("OTM distances cannot be negative")
    if not 0 <= premium_haircut_pct < 100:
        raise ValueError("premium_haircut_pct must be in [0, 100)")

    required = {"date", "symbol", "expiry", "option_type", "strike", "open"}
    missing = sorted(required - {str(c).strip().lower() for c in chain.columns})
    if missing:
        raise ValueError(f"Option chain missing columns: {missing}")

    frame = chain.copy()
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    frame["date"] = pd.to_datetime(frame.date, errors="coerce").dt.normalize()
    frame["expiry"] = pd.to_datetime(frame.expiry, errors="coerce").dt.normalize()
    frame["symbol"] = frame.symbol.astype(str).str.strip().str.upper()
    frame["option_type"] = frame.option_type.astype(str).str.strip().str.upper().replace(
        {"CE": "C", "PE": "P"}
    )
    frame["strike"] = pd.to_numeric(frame.strike, errors="coerce")
    frame["open"] = pd.to_numeric(frame.open, errors="coerce")
    day = pd.Timestamp(trade_date).normalize()
    exp = pd.Timestamp(expiry).normalize()
    if exp <= day:
        raise ValueError("expiry must be after the trade date")
    frame = frame[
        frame.symbol.eq(symbol.strip().upper())
        & frame.date.eq(day)
        & frame.expiry.eq(exp)
        & frame.strike.gt(0)
        & frame.open.gt(0)
    ].copy()
    if frame.empty:
        raise ValueError("No valid option quotes for the exact symbol, date and expiry")

    # Ambiguous duplicate contract keys are rejected, not arbitrarily resolved.
    keys = ["date", "symbol", "expiry", "option_type", "strike"]
    if frame.duplicated(keys, keep=False).any():
        raise ValueError("Ambiguous duplicate option contracts in exact chain")

    call_floor = spot * (1.0 + call_otm_pct / 100.0)
    put_ceiling = spot * (1.0 - put_otm_pct / 100.0)
    calls = frame[
        frame.option_type.eq("C") & frame.strike.ge(call_floor)
    ].sort_values("strike")
    puts = frame[
        frame.option_type.eq("P") & frame.strike.le(put_ceiling)
    ].sort_values("strike", ascending=False)
    if calls.empty:
        raise ValueError("No eligible OTM call contract in exact chain")
    if puts.empty:
        raise ValueError("No eligible protective put contract in exact chain")

    call = calls.iloc[0]
    put = puts.iloc[0]
    haircut = 1.0 - premium_haircut_pct / 100.0
    return CollarContractSelection(
        symbol=symbol.strip().upper(),
        trade_date=day.date().isoformat(),
        expiry=exp.date().isoformat(),
        spot=float(spot),
        lot_size=int(lot_size),
        lots=int(shares // lot_size),
        covered_shares=int(shares),
        call_strike=float(call.strike),
        call_open_mark=float(call.open),
        put_strike=float(put.strike),
        put_open_mark=float(put.open),
        call_otm_pct_actual=(float(call.strike) / spot - 1.0) * 100.0,
        put_otm_pct_actual=(1.0 - float(put.strike) / spot) * 100.0,
        premium_haircut_pct=float(premium_haircut_pct),
        call_credit_per_share_after_haircut=float(call.open) * haircut,
        put_debit_per_share_after_haircut=float(put.open) * (1.0 + premium_haircut_pct / 100.0),
    )
