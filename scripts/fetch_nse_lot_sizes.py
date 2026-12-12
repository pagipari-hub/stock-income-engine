#!/usr/bin/env python3
"""Fetch dated NSE F&O contract masters and extract expiry-specific stock lot sizes."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import time
from datetime import date
from pathlib import Path

import pandas as pd
import requests

SYMBOLS = ("HDFCBANK", "RELIANCE", "IOC", "SBIN")
BASE_URL = "https://nsearchives.nseindia.com/content/fo/NSE_FO_contract_{date}.csv.gz"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
    "Accept": "text/csv,application/gzip,application/octet-stream,*/*",
    "Referer": "https://www.nseindia.com/",
}


def _expiry_dates(values: pd.Series) -> pd.Series:
    numeric = pd.to_numeric(values, errors="coerce")
    if numeric.notna().mean() > 0.95 and numeric.dropna().median() > 100_000_000:
        return pd.to_datetime(numeric, unit="s", origin="1980-01-01", errors="coerce").dt.normalize()
    return pd.to_datetime(values, errors="coerce", dayfirst=True).dt.normalize()


def _monthly_snapshot_dates(underlying_path: str, start_date: date) -> list[pd.Timestamp]:
    frame = pd.read_csv(underlying_path, usecols=["date"])
    frame["date"] = pd.to_datetime(frame.date, errors="coerce").dt.normalize()
    frame = frame.dropna().drop_duplicates().sort_values("date")
    frame = frame[frame.date >= pd.Timestamp(start_date)]
    if frame.empty:
        raise ValueError(f"No underlying sessions on/after {start_date}")
    return (
        frame.assign(month=frame.date.dt.to_period("M"))
        .groupby("month", sort=True).first()["date"].tolist()
    )


def fetch_lot_sizes(underlying_path: str, out_dir: str, start_date: date) -> dict:
    snapshots = _monthly_snapshot_dates(underlying_path, start_date)
    session = requests.Session()
    session.headers.update(HEADERS)
    try:
        session.get("https://www.nseindia.com", timeout=20)
    except requests.RequestException:
        pass

    rows: list[pd.DataFrame] = []
    missing_dates: list[str] = []
    downloaded: list[dict] = []
    for trade_date in snapshots:
        date_token = pd.Timestamp(trade_date).strftime("%d%m%Y")
        url = BASE_URL.format(date=date_token)
        response = None
        for attempt in range(3):
            try:
                response = session.get(url, timeout=45)
                if response.status_code == 404:
                    break
                response.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 2:
                    response = None
                else:
                    time.sleep(1.0 + attempt)
        if response is None or response.status_code == 404:
            missing_dates.append(pd.Timestamp(trade_date).date().isoformat())
            continue

        digest = hashlib.sha256(response.content).hexdigest()
        try:
            master = pd.read_csv(io.BytesIO(response.content), compression="gzip", low_memory=False)
        except Exception as exc:
            raise RuntimeError(f"Could not parse NSE contract master for {date_token}: {exc}") from exc
        master.columns = [str(c).strip() for c in master.columns]
        required = {"TckrSymb", "XpryDt", "NewBrdLotQty", "FinInstrmNm", "OptnTp"}
        missing = sorted(required - set(master.columns))
        if missing:
            raise ValueError(f"{date_token} contract master missing columns: {missing}")

        master["symbol"] = master["TckrSymb"].astype(str).str.strip().str.upper()
        master["instrument"] = master["FinInstrmNm"].astype(str).str.strip().str.upper()
        master["option_type"] = master["OptnTp"].astype(str).str.strip().str.upper()
        master["expiry"] = _expiry_dates(master["XpryDt"])
        master["lot_size"] = pd.to_numeric(master["NewBrdLotQty"], errors="coerce")
        selected = master[
            master.symbol.isin(SYMBOLS)
            & master.instrument.str.contains("OPTSTK", na=False)
            & master.option_type.eq("CE")
            & master.expiry.notna()
            & master.lot_size.gt(0)
        ][["symbol", "expiry", "lot_size"]].copy()
        selected["trade_date"] = pd.Timestamp(trade_date)
        selected["source_url"] = url
        selected["source_sha256"] = digest
        rows.append(selected.drop_duplicates(["trade_date", "symbol", "expiry", "lot_size"]))
        downloaded.append({
            "trade_date": pd.Timestamp(trade_date).date().isoformat(),
            "url": url,
            "sha256": digest,
            "selected_contract_rows": int(len(selected)),
        })
        time.sleep(0.25)

    result = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(
        columns=["symbol", "expiry", "lot_size", "trade_date", "source_url", "source_sha256"]
    )
    if not result.empty:
        conflicts = (
            result.groupby(["trade_date", "symbol", "expiry"]).lot_size.nunique()
            .reset_index(name="lot_size_variants")
        )
        conflict_rows = conflicts[conflicts.lot_size_variants > 1]
    else:
        conflict_rows = pd.DataFrame(columns=["trade_date", "symbol", "expiry", "lot_size_variants"])

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    result.to_csv(out / "historical_lot_sizes.csv", index=False)
    conflict_rows.to_csv(out / "lot_size_conflicts.csv", index=False)
    report = {
        "source": "NSE daily F&O MII contract master",
        "source_url_pattern": BASE_URL,
        "start_date": start_date.isoformat(),
        "snapshot_dates_attempted": len(snapshots),
        "snapshot_dates_downloaded": len(downloaded),
        "snapshot_dates_missing": missing_dates,
        "symbols": list(SYMBOLS),
        "lot_size_rows": int(len(result)),
        "conflicting_trade_date_symbol_expiry_keys": int(len(conflict_rows)),
        "coverage_first_trade_date": None if result.empty else result.trade_date.min().date().isoformat(),
        "coverage_last_trade_date": None if result.empty else result.trade_date.max().date().isoformat(),
        "downloads": downloaded,
        "limitations": [
            "Daily contract masters are available from 5 February 2024 under NSE circular 03/2024; earlier lot-size history is not asserted.",
            "Snapshots are taken on the first trading session of each month, matching the backtest's monthly call-entry dates.",
            "The output records expiry-specific call contract lot size; it is not a broker margin or collateral file.",
        ],
    }
    (out / "lot_size_audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--underlying", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--start-date", default="2024-02-05")
    args = parser.parse_args()
    report = fetch_lot_sizes(
        args.underlying, args.out_dir, date.fromisoformat(args.start_date)
    )
    print(json.dumps(report, indent=2))
    if report["lot_size_rows"] == 0:
        raise SystemExit("No NSE stock-option lot sizes were extracted")


if __name__ == "__main__":
    main()
