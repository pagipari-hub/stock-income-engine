"""Capital- and lot-constrained four-stock covered-call backtest (NSE data)."""
from __future__ import annotations

import argparse
import json
import math
import tempfile
from pathlib import Path

import pandas as pd

from .covered_call import (
    SYMBOLS,
    _apply_share_basis_adjustment,
    _expiry_session,
    _load_corporate_actions,
    _load_dividends,
    _load_symbol_options,
    _monthly_expiry,
    _partition_options,
    _read_underlying,
)


def _load_lot_sizes(path: str, actions: pd.DataFrame) -> pd.DataFrame:
    frame = pd.read_csv(path)
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    required = {"trade_date", "symbol", "expiry", "lot_size"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Lot-size CSV missing columns: {missing}")
    frame["trade_date"] = pd.to_datetime(frame.trade_date, errors="coerce").dt.normalize()
    frame["expiry"] = pd.to_datetime(frame.expiry, errors="coerce").dt.normalize()
    frame["symbol"] = frame.symbol.astype(str).str.strip().str.upper()
    frame["lot_size"] = pd.to_numeric(frame.lot_size, errors="coerce")
    frame = frame.dropna(subset=["trade_date", "expiry", "lot_size"])
    frame = frame[frame.symbol.isin(SYMBOLS) & (frame.lot_size > 0)].copy()

    # Convert historical lot quantities to the same post-action share basis
    # used for underlying prices and option strikes/premiums.
    for symbol, indexes in frame.groupby("symbol", sort=False).groups.items():
        events = actions[actions.symbol.eq(symbol)].sort_values("ex_date")
        if events.empty:
            continue
        event_dates = events.ex_date.to_numpy(dtype="datetime64[ns]")
        factors = events.share_factor.to_numpy(dtype=float)
        suffix_products = pd.Series(factors[::-1]).cumprod().to_numpy()[::-1]
        row_dates = frame.loc[indexes, "trade_date"].to_numpy(dtype="datetime64[ns]")
        positions = pd.Series(event_dates).searchsorted(row_dates, side="right")
        divisors = [1.0 if p >= len(suffix_products) else float(suffix_products[p]) for p in positions]
        frame.loc[indexes, "lot_size"] = (
            frame.loc[indexes, "lot_size"].to_numpy(dtype=float) * divisors
        )
    frame["lot_size"] = frame.lot_size.round().astype("int64")

    conflicts = frame.groupby(["trade_date", "symbol", "expiry"]).lot_size.nunique()
    if (conflicts > 1).any():
        bad = conflicts[conflicts > 1].head(10).to_dict()
        raise ValueError(f"Conflicting expiry-specific lot sizes: {bad}")
    return frame.drop_duplicates(["trade_date", "symbol", "expiry", "lot_size"])


def _lot_size_for(lot_sizes: pd.DataFrame, symbol: str, trade_date, expiry):
    rows = lot_sizes[
        (lot_sizes.symbol == symbol)
        & (lot_sizes.trade_date == trade_date)
        & (lot_sizes.expiry == expiry)
    ]
    if rows.empty:
        return None
    values = rows.lot_size.unique()
    return int(values[0]) if len(values) == 1 else None


def _credit_dividends(
    dividends: pd.DataFrame,
    symbol: str,
    shares: int,
    start_exclusive: pd.Timestamp,
    end_inclusive: pd.Timestamp,
    credited: set[pd.Timestamp],
) -> float:
    if shares <= 0 or end_inclusive <= start_exclusive:
        return 0.0
    rows = dividends[
        (dividends.symbol == symbol)
        & (dividends.ex_date > start_exclusive)
        & (dividends.ex_date <= end_inclusive)
        & (~dividends.ex_date.isin(credited))
    ]
    amount = float(rows.dividend_per_share.sum()) * shares
    credited.update(pd.Timestamp(x) for x in rows.ex_date)
    return amount


def _simulate_symbol_target(
    symbol: str,
    underlying: pd.DataFrame,
    options: pd.DataFrame,
    lot_sizes: pd.DataFrame,
    dividends: pd.DataFrame,
    target_pct: float,
    capital: float,
    haircut_pct: float,
    repurchase_after_assignment: bool,
) -> tuple[list[dict], dict]:
    u = underlying[underlying.symbol.eq(symbol)].sort_values("date").set_index("date")
    symbol_lots = lot_sizes[lot_sizes.symbol.eq(symbol)].sort_values("trade_date")
    if u.empty or symbol_lots.empty:
        return [], {"symbol": symbol, "target_otm_pct": target_pct, "status": "NO_DATA"}

    monthly_entries = (
        symbol_lots[["trade_date"]]
        .drop_duplicates()
        .assign(month=lambda x: x.trade_date.dt.to_period("M"))
        .groupby("month", sort=True)
        .first()["trade_date"]
        .tolist()
    )
    first_entry = None
    first_expiry = None
    first_lot = None
    for candidate in monthly_entries:
        candidate = pd.Timestamp(candidate)
        if candidate not in u.index:
            continue
        expiry = _monthly_expiry(options, candidate)
        if expiry is None:
            continue
        lot = _lot_size_for(symbol_lots, symbol, candidate, expiry)
        if lot:
            candidate_price = float(u.loc[candidate, "open"])
            if math.floor(capital / (candidate_price * lot)) >= 1:
                first_entry, first_expiry, first_lot = candidate, expiry, lot
                break
    if first_entry is None:
        return [], {
            "symbol": symbol,
            "target_otm_pct": target_pct,
            "status": "CAPITAL_OR_LOT_SIZE_INSUFFICIENT",
            "capital_per_stock": capital,
        }

    initial_price = float(u.loc[first_entry, "open"])
    initial_lots = math.floor(capital / (initial_price * first_lot))
    initial_shares = int(initial_lots * first_lot)
    initial_cash = float(capital - initial_shares * initial_price)
    cash = initial_cash
    shares = initial_shares
    first_date = first_entry
    last_date = pd.Timestamp(u.index.max())
    dividend_events = dividends[dividends.symbol.eq(symbol)].sort_values("ex_date")
    credited: set[pd.Timestamp] = set()
    dividend_total = 0.0
    premium_total = 0.0
    assigned_contracts = 0
    skipped_cash = 0
    missing_lot_size = 0
    trades: list[dict] = []
    last_dividend_check = first_date
    trading_dates = pd.Series(u.index)

    for entry in monthly_entries:
        entry = pd.Timestamp(entry)
        if entry < first_date or entry not in u.index:
            continue
        dividend_cash = _credit_dividends(
            dividend_events, symbol, shares, last_dividend_check, entry, credited
        )
        cash += dividend_cash
        dividend_total += dividend_cash
        last_dividend_check = entry

        expiry = _monthly_expiry(options, entry)
        if expiry is None:
            continue
        lot = _lot_size_for(symbol_lots, symbol, entry, expiry)
        if lot is None:
            missing_lot_size += 1
            continue
        spot_open = float(u.loc[entry, "open"])

        if shares == 0:
            if not repurchase_after_assignment:
                continue
            lots_to_buy = math.floor((cash + 1e-9) / (spot_open * lot))
            if lots_to_buy < 1:
                skipped_cash += 1
                continue
            shares = int(lots_to_buy * lot)
            cash -= shares * spot_open

        covered_shares = (shares // lot) * lot
        if covered_shares <= 0:
            continue
        expiry_session = _expiry_session(trading_dates, expiry)
        if expiry_session is None or expiry_session <= entry or expiry_session > last_date:
            continue

        chain = options[(options.date == entry) & (options.expiry == expiry)]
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

        premium_per_share = raw_premium * (1.0 - haircut_pct / 100.0)
        premium_cash = premium_per_share * covered_shares
        cash += premium_cash
        premium_total += premium_cash

        expiry_close = float(u.loc[expiry_session, "close"])
        dividend_cash = _credit_dividends(
            dividend_events, symbol, shares, last_dividend_check, expiry_session, credited
        )
        cash += dividend_cash
        dividend_total += dividend_cash
        last_dividend_check = expiry_session

        assigned = expiry_close > strike
        contracts = covered_shares // lot
        if assigned:
            cash += strike * covered_shares
            shares -= covered_shares
            assigned_contracts += int(contracts)

        trades.append({
            "symbol": symbol,
            "target_otm_pct": target_pct,
            "entry_date": entry.date().isoformat(),
            "expiry": expiry.date().isoformat(),
            "expiry_session": expiry_session.date().isoformat(),
            "lot_size_current_share_basis": lot,
            "contracts_written": int(contracts),
            "covered_shares": int(covered_shares),
            "shares_held_before_call": int(shares + (covered_shares if assigned else 0)),
            "underlying_entry_open": round(spot_open, 4),
            "call_strike": round(strike, 4),
            "otm_pct_actual": round((strike / spot_open - 1) * 100, 4),
            "call_open_mark": round(raw_premium, 4),
            "premium_after_haircut_per_share": round(premium_per_share, 4),
            "premium_cash_received": round(premium_cash, 2),
            "underlying_expiry_close": round(expiry_close, 4),
            "assigned_physical_delivery_assumed": assigned,
            "assignment_cash_received": round(strike * covered_shares if assigned else 0.0, 2),
            "dividend_cash_received": round(dividend_cash, 2),
        })

    final_dividend_cash = _credit_dividends(
        dividend_events, symbol, shares, last_dividend_check, last_date, credited
    )
    cash += final_dividend_cash
    dividend_total += final_dividend_cash
    final_close = float(u.loc[last_date, "close"])
    ending_wealth = cash + shares * final_close

    buy_hold_dividend_per_share = float(
        dividend_events[
            (dividend_events.ex_date > first_date)
            & (dividend_events.ex_date <= last_date)
        ].dividend_per_share.sum()
    )
    buy_hold_wealth = (
        initial_cash
        + initial_shares * final_close
        + initial_shares * buy_hold_dividend_per_share
    )
    summary = {
        "symbol": symbol,
        "target_otm_pct": target_pct,
        "status": "OK",
        "start_date": first_date.date().isoformat(),
        "end_date": last_date.date().isoformat(),
        "capital_per_stock": round(capital, 2),
        "initial_share_price": round(initial_price, 4),
        "initial_lot_size_current_share_basis": int(first_lot),
        "initial_lots": int(initial_lots),
        "initial_shares": initial_shares,
        "initial_cash_reserve": round(initial_cash, 2),
        "trades": len(trades),
        "assigned_contracts": assigned_contracts,
        "months_skipped_insufficient_cash": skipped_cash,
        "months_missing_lot_size": missing_lot_size,
        "option_premium_cash_net": round(premium_total, 2),
        "dividend_cash_received": round(dividend_total, 2),
        "ending_shares": int(shares),
        "ending_cash": round(cash, 2),
        "ending_wealth": round(ending_wealth, 2),
        "covered_call_total_return_pct": round((ending_wealth / capital - 1) * 100, 4),
        "buy_hold_ending_wealth": round(buy_hold_wealth, 2),
        "buy_hold_total_return_pct": round((buy_hold_wealth / capital - 1) * 100, 4),
        "net_outperformance_vs_buy_hold": round(ending_wealth - buy_hold_wealth, 2),
    }
    return trades, summary


def run_contract_level_backtest(
    underlying_path: str,
    options_path: str,
    lot_sizes_path: str,
    *,
    corporate_actions_path: str | None = None,
    dividends_path: str | None = None,
    capital_per_stock: float = 1_000_000,
    targets: tuple[float, ...] = (3.0, 5.0),
    premium_haircut_pct: float = 5.0,
    repurchase_after_assignment: bool = False,
    chunksize: int = 250_000,
) -> tuple[pd.DataFrame, dict]:
    if capital_per_stock <= 0:
        raise ValueError("Capital per stock must be positive")
    if not targets or any(x <= 0 for x in targets):
        raise ValueError("Targets must be positive OTM percentages")
    if not (0 <= premium_haircut_pct < 100):
        raise ValueError("Premium haircut must be in [0, 100)")

    actions = _load_corporate_actions(corporate_actions_path)
    underlying = _apply_share_basis_adjustment(
        _read_underlying(underlying_path), actions, ["open", "high", "low", "close"]
    )
    dividends = _load_dividends(dividends_path, actions)
    lot_sizes = _load_lot_sizes(lot_sizes_path, actions)

    all_trades: list[dict] = []
    results: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="covered-call-contract-options-") as temp:
        partitions = _partition_options(options_path, Path(temp), chunksize)
        for symbol in SYMBOLS:
            path = partitions.get(symbol)
            if path is None:
                continue
            symbol_options, _duplicates = _load_symbol_options(path, actions)
            for target in targets:
                trades, result = _simulate_symbol_target(
                    symbol,
                    underlying,
                    symbol_options,
                    lot_sizes,
                    dividends,
                    target,
                    capital_per_stock,
                    premium_haircut_pct,
                    repurchase_after_assignment,
                )
                results.append(result)
                all_trades.extend(trades)

    summary = {
        "mode": "capital-constrained, whole-lot covered-call simulation",
        "dataset": "NSE daily cash and stock-option OHLC archive",
        "symbols": list(SYMBOLS),
        "capital_per_stock": capital_per_stock,
        "total_capital_for_four_sleeves": capital_per_stock * len(SYMBOLS),
        "targets_otm_pct": list(targets),
        "premium_haircut_pct": premium_haircut_pct,
        "repurchase_after_assignment": repurchase_after_assignment,
        "corporate_action_adjustment_applied": not actions.empty,
        "corporate_action_events_for_four_stocks": int(len(actions)),
        "dividend_events_for_four_stocks": int(len(dividends)),
        "lot_size_snapshot_dates": int(lot_sizes.trade_date.nunique()),
        "lot_size_source": "NSE daily F&O MII contract master, NewBrdLotQty",
        "historical_lot_size_coverage_starts": (
            None if lot_sizes.empty else lot_sizes.trade_date.min().date().isoformat()
        ),
        "historical_lot_size_coverage_ends": (
            None if lot_sizes.empty else lot_sizes.trade_date.max().date().isoformat()
        ),
        "execution_assumptions": [
            "Calls are written only against whole lots covered by shares held.",
            "No shares are automatically repurchased after assignment unless the explicit repurchase sensitivity is enabled.",
            "Option open mark receives the configured premium haircut.",
            "Assignment is assumed when expiry-session close is above strike.",
            "Brokerage, STT, exchange charges, GST, stamp duty, exercise/settlement charges and tax are excluded.",
            "Daily OHLC cannot establish executable bid/ask fills or intraday path.",
        ],
        "results": results,
    }
    return pd.DataFrame(all_trades), summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--underlying", required=True)
    parser.add_argument("--options", required=True)
    parser.add_argument("--lot-sizes", required=True)
    parser.add_argument("--corporate-actions")
    parser.add_argument("--dividends")
    parser.add_argument("--capital-per-stock", type=float, default=1_000_000)
    parser.add_argument("--targets", default="3,5")
    parser.add_argument("--premium-haircut-pct", type=float, default=5.0)
    parser.add_argument("--repurchase-after-assignment", action="store_true", default=False)
    parser.add_argument("--out", default="covered-call-contract-results")
    args = parser.parse_args()
    trades, summary = run_contract_level_backtest(
        args.underlying,
        args.options,
        args.lot_sizes,
        corporate_actions_path=args.corporate_actions,
        dividends_path=args.dividends,
        capital_per_stock=args.capital_per_stock,
        targets=tuple(float(x) for x in args.targets.split(",") if x.strip()),
        premium_haircut_pct=args.premium_haircut_pct,
        repurchase_after_assignment=args.repurchase_after_assignment,
    )
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    trades.to_csv(out / "covered_call_contract_trades.csv", index=False)
    (out / "covered_call_contract_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
