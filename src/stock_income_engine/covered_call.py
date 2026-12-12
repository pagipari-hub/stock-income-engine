"""Research-only covered-call backtest using daily NSE OHLC archive.

The archive has no bid/ask quotes or intraday path. We therefore use option
open as an indicative entry mark, haircut the received premium, and settle
shares at the underlying expiry close. Results are per underlying share until
verified historical lot sizes are supplied.
"""
from __future__ import annotations

import argparse
import json
import math
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

SYMBOLS = ("HDFCBANK", "RELIANCE", "IOC", "SBIN")
KEY = ["date", "symbol", "expiry", "option_type", "strike"]


def _read_underlying(path: str) -> pd.DataFrame:
    frame = pd.read_csv(path)
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    required = {"date", "symbol", "open", "high", "low", "close"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Underlying CSV missing columns: {missing}")
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    frame["symbol"] = frame["symbol"].astype(str).str.strip().str.upper()
    for col in ("open", "high", "low", "close"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame[frame.symbol.isin(SYMBOLS)].copy()
    frame = frame.dropna(subset=["date", "open", "close"])
    frame = frame[(frame.open > 0) & (frame.close > 0)]
    duplicates = int(frame.duplicated(["symbol", "date"], keep=False).sum())
    frame = frame.sort_values(["symbol", "date"]).drop_duplicates(
        ["symbol", "date"], keep=False
    )
    if frame.empty:
        raise ValueError("No usable underlying observations for the four stocks")
    frame.attrs["duplicate_underlying_rows_removed"] = duplicates
    return frame


def _partition_options(path: str, directory: Path, chunksize: int) -> dict[str, Path]:
    header = pd.read_csv(path, nrows=0)
    header.columns = [str(c).strip().lower() for c in header.columns]
    required = set(KEY + ["open", "high", "low", "close"])
    missing = sorted(required - set(header.columns))
    if missing:
        raise ValueError(f"Options CSV missing columns: {missing}")
    outputs: dict[str, Path] = {}
    for chunk in pd.read_csv(path, chunksize=chunksize):
        chunk.columns = [str(c).strip().lower() for c in chunk.columns]
        chunk["symbol"] = chunk["symbol"].astype(str).str.strip().str.upper()
        chunk = chunk[chunk.symbol.isin(SYMBOLS)].copy()
        if chunk.empty:
            continue
        chunk["option_type"] = chunk["option_type"].astype(str).str.strip().str.upper()
        chunk["option_type"] = chunk["option_type"].replace({"CE": "C", "PE": "P"})
        chunk["date"] = pd.to_datetime(chunk["date"], errors="coerce").dt.normalize()
        chunk["expiry"] = pd.to_datetime(chunk["expiry"], errors="coerce").dt.normalize()
        for col in ("strike", "open", "high", "low", "close"):
            chunk[col] = pd.to_numeric(chunk[col], errors="coerce")
        for symbol, group in chunk.groupby("symbol", sort=False):
            target = directory / f"{symbol}.csv"
            group.to_csv(target, mode="a", header=not target.exists(), index=False)
            outputs[symbol] = target
    return outputs


def _load_symbol_options(path: Path, actions: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    frame = pd.read_csv(path, parse_dates=["date", "expiry"])
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    frame["date"] = pd.to_datetime(frame.date, errors="coerce").dt.normalize()
    frame["expiry"] = pd.to_datetime(frame.expiry, errors="coerce").dt.normalize()
    frame["option_type"] = frame.option_type.astype(str).str.upper().replace(
        {"CE": "C", "PE": "P"}
    )
    for col in ("strike", "open", "high", "low", "close"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame.dropna(subset=["date", "expiry", "strike", "open"])
    frame = frame[(frame.strike > 0) & (frame.open > 0)]
    duplicate_rows = int(frame.duplicated(KEY, keep=False).sum())
    # Ambiguous duplicate keys are excluded in full, including duplicates
    # that were split across the original source CSV's read chunks.
    frame = frame.drop_duplicates(KEY, keep=False)
    frame = _apply_share_basis_adjustment(frame, actions, ["strike", "open", "high", "low", "close"])
    frame = frame[frame.option_type.eq("C")].sort_values(
        ["date", "expiry", "strike"]
    )
    return frame, duplicate_rows


def _load_corporate_actions(path: str | None) -> pd.DataFrame:
    if not path:
        return pd.DataFrame(columns=["symbol", "ex_date", "share_factor"])
    frame = pd.read_csv(path)
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    required = {"symbol", "ex_date", "share_factor"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Corporate-action CSV missing columns: {missing}")
    frame["symbol"] = frame.symbol.astype(str).str.strip().str.upper()
    frame["ex_date"] = pd.to_datetime(frame.ex_date, errors="coerce").dt.normalize()
    frame["share_factor"] = pd.to_numeric(frame.share_factor, errors="coerce")
    frame = frame.dropna(subset=["ex_date", "share_factor"])
    frame = frame[frame.symbol.isin(SYMBOLS) & (frame.share_factor > 0)]
    return frame.drop_duplicates(["symbol", "ex_date", "share_factor"])


def _apply_share_basis_adjustment(
    frame: pd.DataFrame, actions: pd.DataFrame, value_columns: list[str],
    *, date_column: str = "date",
) -> pd.DataFrame:
    if actions.empty or frame.empty:
        return frame
    out = frame.copy()
    for column in value_columns:
        out[column] = pd.to_numeric(out[column], errors="coerce").astype(float)
    for symbol, indexes in out.groupby("symbol", sort=False).groups.items():
        events = actions[actions.symbol.eq(symbol)].sort_values("ex_date")
        if events.empty:
            continue
        event_dates = events.ex_date.to_numpy(dtype="datetime64[ns]")
        factors = events.share_factor.to_numpy(dtype=float)
        suffix_products = np.cumprod(factors[::-1])[::-1]
        row_dates = pd.to_datetime(out.loc[indexes, date_column]).to_numpy(dtype="datetime64[ns]")
        positions = np.searchsorted(event_dates, row_dates, side="right")
        divisors = np.ones(len(positions), dtype=float)
        valid = positions < len(suffix_products)
        divisors[valid] = suffix_products[positions[valid]]
        for column in value_columns:
            values = pd.to_numeric(out.loc[indexes, column], errors="coerce").to_numpy(dtype=float)
            out.loc[indexes, column] = values / divisors
    return out


def _load_dividends(path: str | None, actions: pd.DataFrame) -> pd.DataFrame:
    if not path:
        return pd.DataFrame(columns=["symbol", "ex_date", "dividend_per_share"])
    frame = pd.read_csv(path)
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    required = {"symbol", "ex_date", "dividend_per_share"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Dividend CSV missing columns: {missing}")
    frame["symbol"] = frame.symbol.astype(str).str.strip().str.upper()
    frame["ex_date"] = pd.to_datetime(frame.ex_date, errors="coerce").dt.normalize()
    frame["dividend_per_share"] = pd.to_numeric(
        frame.dividend_per_share, errors="coerce"
    )
    frame = frame.dropna(subset=["ex_date", "dividend_per_share"])
    frame = frame[frame.symbol.isin(SYMBOLS)].drop_duplicates(
        ["symbol", "ex_date", "dividend_per_share"]
    )
    return _apply_share_basis_adjustment(
        frame, actions, ["dividend_per_share"], date_column="ex_date"
    )


def _monthly_expiry(chain: pd.DataFrame, entry_date: pd.Timestamp):
    candidates = chain.loc[
        (chain.date == entry_date)
        & (chain.expiry >= entry_date + pd.Timedelta(days=7)),
        "expiry",
    ].dropna().unique()
    if not len(candidates):
        return None
    expiries = sorted(pd.Timestamp(x) for x in candidates)
    month = min((x.year, x.month) for x in expiries)
    return max(x for x in expiries if (x.year, x.month) == month)


def _expiry_session(dates: pd.Series, expiry: pd.Timestamp):
    eligible = dates[dates <= expiry]
    if eligible.empty:
        return None
    return pd.Timestamp(eligible.max())


def _run_one_target(
    symbol: str,
    underlying: pd.DataFrame,
    options: pd.DataFrame,
    dividends: pd.DataFrame,
    target_pct: float,
    premium_haircut_pct: float,
) -> tuple[list[dict], dict]:
    u = underlying.sort_values("date").set_index("date")
    dates = pd.Series(u.index, index=range(len(u)))
    first_date = pd.Timestamp(u.index.min())
    last_date = pd.Timestamp(u.index.max())
    initial_price = float(u.iloc[0].open)
    cash = 0.0
    shares = 1.0
    months_skipped_insufficient_cash = 0
    trades: list[dict] = []
    monthly_entries = (
        u.reset_index()[["date"]]
        .assign(month=lambda x: x.date.dt.to_period("M"))
        .groupby("month", sort=True)
        .first()["date"]
        .tolist()
    )

    divs = dividends[dividends.symbol.eq(symbol)].sort_values("ex_date")
    credited_dividend_dates: set[pd.Timestamp] = set()
    dividend_total = 0.0
    last_dividend_check = first_date

    def credit_dividends(start_exclusive: pd.Timestamp, end_inclusive: pd.Timestamp) -> float:
        nonlocal cash, dividend_total
        if shares <= 0 or end_inclusive <= start_exclusive:
            return 0.0
        eligible = divs[(divs.ex_date > start_exclusive) & (divs.ex_date <= end_inclusive)
                        & (~divs.ex_date.isin(credited_dividend_dates))]
        amount = float(eligible.dividend_per_share.sum())
        cash += amount
        dividend_total += amount
        credited_dividend_dates.update(pd.Timestamp(x) for x in eligible.ex_date)
        return amount

    for entry_date in monthly_entries:
        entry_date = pd.Timestamp(entry_date)
        if entry_date not in u.index:
            continue
        # Credit ex-dates only while the share is actually held. This also
        # captures dividends in months where no usable call quote exists.
        credit_dividends(last_dividend_check, entry_date)
        last_dividend_check = entry_date
        spot_open = float(u.loc[entry_date, "open"])
        if shares == 0:
            # Never borrow to restore coverage; remain in cash if a share is unaffordable.
            if cash + 1e-9 < spot_open:
                months_skipped_insufficient_cash += 1
                continue
            cash -= spot_open
            shares = 1.0

        expiry = _monthly_expiry(options, entry_date)
        if expiry is None:
            continue
        expiry_session = _expiry_session(pd.Series(u.index), expiry)
        if expiry_session is None or expiry_session <= entry_date:
            continue
        if expiry_session > last_date:
            continue

        chain = options[(options.date == entry_date) & (options.expiry == expiry)]
        if chain.empty:
            continue
        threshold = spot_open * (1.0 + target_pct / 100.0)
        eligible = chain[chain.strike >= threshold].sort_values("strike")
        if eligible.empty:
            continue
        quote = eligible.iloc[0]
        strike = float(quote.strike)
        raw_premium = float(quote.open)
        if not math.isfinite(raw_premium) or raw_premium <= 0:
            continue
        received = raw_premium * (1.0 - premium_haircut_pct / 100.0)
        cash += received

        expiry_close = float(u.loc[expiry_session, "close"])
        dividend_cash = credit_dividends(last_dividend_check, expiry_session)
        last_dividend_check = expiry_session

        assigned = expiry_close > strike
        if assigned:
            cash += strike
            shares = 0.0

        capped_share_value = min(expiry_close, strike)
        cycle_stock_pnl = capped_share_value - spot_open
        trades.append({
            "symbol": symbol,
            "target_otm_pct": target_pct,
            "entry_date": entry_date.date().isoformat(),
            "expiry": expiry.date().isoformat(),
            "expiry_session": expiry_session.date().isoformat(),
            "underlying_entry_open": round(spot_open, 4),
            "call_strike": round(strike, 4),
            "otm_pct_actual": round((strike / spot_open - 1) * 100, 4),
            "call_open_mark": round(raw_premium, 4),
            "premium_after_haircut_per_share": round(received, 4),
            "underlying_expiry_close": round(expiry_close, 4),
            "assigned_physical_delivery_assumed": assigned,
            "dividend_per_share_credited": round(dividend_cash, 4),
            "covered_interval_stock_pnl_per_share": round(cycle_stock_pnl, 4),
            "covered_interval_total_per_share": round(
                cycle_stock_pnl + received + dividend_cash, 4
            ),
        })

    final_close = float(u.iloc[-1].close)
    credit_dividends(last_dividend_check, last_date)
    final_wealth = cash + shares * final_close
    buy_hold_dividend = float(
        divs[(divs.ex_date > first_date) & (divs.ex_date <= last_date)].dividend_per_share.sum()
    )
    buy_hold_wealth = final_close + buy_hold_dividend
    summary = {
        "symbol": symbol,
        "target_otm_pct": target_pct,
        "first_session": first_date.date().isoformat(),
        "last_session": last_date.date().isoformat(),
        "initial_share_price": round(initial_price, 4),
        "final_share_close": round(final_close, 4),
        "trades": len(trades),
        "assigned_calls": sum(bool(t["assigned_physical_delivery_assumed"]) for t in trades),
        "months_skipped_insufficient_cash": months_skipped_insufficient_cash,
        "option_premium_net_per_share": round(sum(t["premium_after_haircut_per_share"] for t in trades), 4),
        "dividends_credited_per_share": round(dividend_total, 4),
        "ending_shares": int(shares),
        "ending_cash_per_initial_share": round(cash, 4),
        "covered_call_ending_wealth_per_initial_share": round(final_wealth, 4),
        "covered_call_total_return_pct": round((final_wealth / initial_price - 1) * 100, 4),
        "buy_hold_ending_wealth_per_share": round(buy_hold_wealth, 4),
        "buy_hold_total_return_pct": round((buy_hold_wealth / initial_price - 1) * 100, 4),
        "dividend_data_supplied": not dividends.empty,
        "limitations": [
            "One-share normalized simulation; historical lot sizes are not present in the archive.",
            "Daily OHLC only: option open is an indicative mark, not a guaranteed executable bid.",
            f"Option premium is reduced by a {premium_haircut_pct:.2f}% model haircut; brokerage, STT, exchange charges and taxes are excluded.",
            "Physical assignment is assumed when expiry close is above strike; broker-specific settlement charges and funding are excluded.",
            "Dividend income is included only when a dividend CSV is supplied with symbol, ex_date and dividend_per_share.",
        ],
    }
    return trades, summary


def run_covered_call_backtest(
    underlying_path: str,
    options_path: str,
    *,
    targets: tuple[float, ...] = (3.0, 5.0),
    premium_haircut_pct: float = 5.0,
    dividends_path: str | None = None,
    corporate_actions_path: str | None = None,
    chunksize: int = 250_000,
) -> tuple[pd.DataFrame, dict]:
    if not targets or any(x <= 0 for x in targets):
        raise ValueError("Targets must be positive OTM percentages")
    if not (0 <= premium_haircut_pct < 100):
        raise ValueError("Premium haircut must be in [0, 100)")
    actions = _load_corporate_actions(corporate_actions_path)
    underlying = _read_underlying(underlying_path)
    underlying = _apply_share_basis_adjustment(
        underlying, actions, ["open", "high", "low", "close"]
    )
    dividends = _load_dividends(dividends_path, actions)
    all_trades: list[dict] = []
    summaries: list[dict] = []
    duplicate_option_rows: dict[str, int] = {}
    duplicate_underlying_rows = int(
        underlying.attrs.get("duplicate_underlying_rows_removed", 0)
    )

    with tempfile.TemporaryDirectory(prefix="covered-call-options-") as temp:
        partitions = _partition_options(options_path, Path(temp), chunksize)
        for symbol in SYMBOLS:
            symbol_u = underlying[underlying.symbol.eq(symbol)].copy()
            path = partitions.get(symbol)
            if symbol_u.empty or path is None:
                continue
            symbol_o, duplicates = _load_symbol_options(path, actions)
            duplicate_option_rows[symbol] = duplicates
            for target in targets:
                trades, summary = _run_one_target(
                    symbol, symbol_u, symbol_o, dividends, target, premium_haircut_pct
                )
                all_trades.extend(trades)
                summaries.append(summary)

    if not summaries:
        raise ValueError("No four-stock covered-call cases could be evaluated")
    summary = {
        "dataset": "NSE daily cash and stock-option OHLC archive",
        "symbols": list(SYMBOLS),
        "strategy": "First trading session each calendar month; sell nearest listed call strike at or above spot plus OTM target; hold to monthly expiry; assume physical delivery when expiry close is above strike.",
        "targets_otm_pct": list(targets),
        "premium_haircut_pct": premium_haircut_pct,
        "duplicate_underlying_rows_removed": duplicate_underlying_rows,
        "duplicate_option_rows_excluded_by_symbol": duplicate_option_rows,
        "corporate_action_adjustment_applied": not actions.empty,
        "corporate_action_events": int(len(actions)),
        "historical_lot_sizes_available": False,
        "contract_level_results": "BLOCKED — historical expiry-specific NSE lot sizes are not included in the archive.",
        "costs": "Brokerage, STT, exchange charges, GST and taxes excluded.",
        "results": summaries,
    }
    return pd.DataFrame(all_trades), summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--underlying", required=True)
    parser.add_argument("--options", required=True)
    parser.add_argument("--out", default="covered-call-results")
    parser.add_argument("--dividends")
    parser.add_argument("--corporate-actions")
    parser.add_argument("--targets", default="3,5")
    parser.add_argument("--premium-haircut-pct", type=float, default=5.0)
    parser.add_argument("--chunksize", type=int, default=250_000)
    args = parser.parse_args()
    targets = tuple(float(x.strip()) for x in args.targets.split(",") if x.strip())
    trades, summary = run_covered_call_backtest(
        args.underlying,
        args.options,
        targets=targets,
        premium_haircut_pct=args.premium_haircut_pct,
        dividends_path=args.dividends,
        corporate_actions_path=args.corporate_actions,
        chunksize=args.chunksize,
    )
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    trades.to_csv(out / "covered_call_trades.csv", index=False)
    (out / "covered_call_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
