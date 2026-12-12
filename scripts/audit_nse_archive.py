#!/usr/bin/env python3
"""Audit and extract the four target stocks from the archived NSE CSV dataset.

The source archive is restored by the GitHub Actions workflow. This script
keeps only HDFCBANK, RELIANCE, IOC and SBIN, preserving the original daily
OHLC observations. It does not infer lot sizes, fills, or broker margins.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

SYMBOLS = ("HDFCBANK", "RELIANCE", "IOC", "SBIN")
UNDERLYING_COLUMNS = ("date", "symbol", "open", "high", "low", "close")
OPTION_COLUMNS = (
    "date", "symbol", "expiry", "option_type", "strike",
    "open", "high", "low", "close",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_headers(path: Path, required: tuple[str, ...]) -> None:
    header = pd.read_csv(path, nrows=0)
    columns = {str(name).strip().lower() for name in header.columns}
    missing = sorted(set(required) - columns)
    if missing:
        raise ValueError(f"{path.name}: missing required columns: {missing}")


def extract_csv(
    source: Path,
    destination: Path,
    required: tuple[str, ...],
    *,
    chunksize: int,
    is_options: bool,
) -> dict:
    validate_headers(source, required)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.unlink(missing_ok=True)

    total_rows = 0
    target_rows = 0
    bad_ohlc_rows = 0
    nonpositive_close_rows = 0
    duplicate_keys_within_chunks = 0
    per_symbol: dict[str, dict] = {
        symbol: {"rows": 0, "first_date": None, "last_date": None,
                 "sessions": 0, "expiries": 0, "call_rows": 0,
                 "put_rows": 0}
        for symbol in SYMBOLS
    }
    seen_dates: dict[str, set[str]] = {symbol: set() for symbol in SYMBOLS}
    seen_expiries: dict[str, set[str]] = {symbol: set() for symbol in SYMBOLS}
    usecols = list(required)
    key_columns = (
        ["date", "symbol", "expiry", "option_type", "strike"]
        if is_options else ["date", "symbol"]
    )

    for chunk in pd.read_csv(source, usecols=usecols, chunksize=chunksize):
        chunk.columns = [str(c).strip().lower() for c in chunk.columns]
        total_rows += len(chunk)
        chunk["symbol"] = chunk["symbol"].astype(str).str.strip().str.upper()
        chunk = chunk[chunk["symbol"].isin(SYMBOLS)].copy()
        if chunk.empty:
            continue

        target_rows += len(chunk)
        duplicate_keys_within_chunks += int(chunk.duplicated(key_columns, keep=False).sum())
        for col in ("open", "high", "low", "close", "strike"):
            if col in chunk.columns:
                chunk[col] = pd.to_numeric(chunk[col], errors="coerce")
        if is_options:
            chunk["option_type"] = chunk["option_type"].astype(str).str.strip().str.upper()
            chunk["option_type"] = chunk["option_type"].replace({"CE": "C", "PE": "P"})
            chunk["date"] = pd.to_datetime(chunk["date"], errors="coerce").dt.strftime("%Y-%m-%d")
            chunk["expiry"] = pd.to_datetime(chunk["expiry"], errors="coerce").dt.strftime("%Y-%m-%d")
        else:
            chunk["date"] = pd.to_datetime(chunk["date"], errors="coerce").dt.strftime("%Y-%m-%d")

        prices = chunk[["open", "high", "low", "close"]]
        invalid = prices.isna().any(axis=1) | (prices <= 0).any(axis=1)
        bad_ohlc_rows += int(invalid.sum())
        nonpositive_close_rows += int((chunk["close"].isna() | (chunk["close"] <= 0)).sum())

        for symbol, group in chunk.groupby("symbol", sort=False):
            stats = per_symbol[symbol]
            stats["rows"] += len(group)
            valid_dates = group["date"].dropna().astype(str)
            if not valid_dates.empty:
                dates = valid_dates.tolist()
                first, last = min(dates), max(dates)
                stats["first_date"] = first if stats["first_date"] is None else min(stats["first_date"], first)
                stats["last_date"] = last if stats["last_date"] is None else max(stats["last_date"], last)
                seen_dates[symbol].update(dates)
            if is_options:
                valid_expiries = group["expiry"].dropna().astype(str)
                seen_expiries[symbol].update(valid_expiries.tolist())
                stats["call_rows"] += int(group["option_type"].eq("C").sum())
                stats["put_rows"] += int(group["option_type"].eq("P").sum())

        chunk.to_csv(destination, mode="a", header=not destination.exists(), index=False)

    for symbol in SYMBOLS:
        per_symbol[symbol]["sessions"] = len(seen_dates[symbol])
        per_symbol[symbol]["expiries"] = len(seen_expiries[symbol])

    return {
        "source_file": source.name,
        "source_bytes": source.stat().st_size,
        "source_sha256": sha256_file(source),
        "total_source_rows": total_rows,
        "target_rows": target_rows,
        "filtered_file": str(destination),
        "filtered_bytes": destination.stat().st_size if destination.exists() else 0,
        "bad_ohlc_rows": bad_ohlc_rows,
        "nonpositive_close_rows": nonpositive_close_rows,
        "duplicate_keys_detected_within_chunks_only": duplicate_keys_within_chunks,
        "duplicate_note": "Duplicates spanning different chunks are not counted by this audit; the backtest must deduplicate by full contract key before simulation.",
        "by_symbol": per_symbol,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("nse-data"))
    parser.add_argument("--out-dir", type=Path, default=Path("reports/nse-archive-audit"))
    parser.add_argument("--chunksize", type=int, default=250_000)
    args = parser.parse_args()
    if args.chunksize <= 0:
        parser.error("--chunksize must be positive")

    underlying = args.data_dir / "underlying.csv"
    options = args.data_dir / "options.csv"
    missing = args.data_dir / "missing_sessions.csv"
    for path in (underlying, options):
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Required archived file missing or empty: {path}")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    underlying_result = extract_csv(
        underlying, args.out_dir / "target_underlying.csv",
        UNDERLYING_COLUMNS, chunksize=args.chunksize, is_options=False,
    )
    options_result = extract_csv(
        options, args.out_dir / "target_options.csv",
        OPTION_COLUMNS, chunksize=args.chunksize, is_options=True,
    )

    missing_rows = 0
    missing_file_present = missing.is_file()
    if missing_file_present:
        missing_rows = len(pd.read_csv(missing))

    report = {
        "dataset": "NSE historical cash and stock-options bhavcopy",
        "symbols": list(SYMBOLS),
        "source_range_expected": ["2019-01-01", "2026-12-01"],
        "missing_sessions_file_present": missing_file_present,
        "incomplete_session_rows": missing_rows,
        "underlying": underlying_result,
        "options": options_result,
        "limitations": [
            "The normalized source options CSV does not contain historical contract lot sizes.",
            "The archive contains daily OHLC marks, not bid/ask quotes or intraday execution paths.",
            "This audit does not establish Angel One pledge eligibility, margin, or physical-settlement funding.",
            "No performance result is produced by this audit.",
        ],
    }
    report_path = args.out_dir / "dataset_audit.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
