#!/usr/bin/env python3
"""Fetch exact-date NSE F&O MII contract masters for technical entry sessions.

No monthly substitution is permitted. Each output row retains the requested
trade date, official source URL and SHA-256 of the downloaded source bytes.
"""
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
FIRST_AVAILABLE_DATE = date(2024, 2, 5)


def parse_master(content: bytes, trade_date: date, source_url: str, sha256: str) -> pd.DataFrame:
    master = pd.read_csv(io.BytesIO(content), compression="gzip", low_memory=False)
    master.columns = [str(c).strip() for c in master.columns]
    required = {"TckrSymb", "XpryDt", "NewBrdLotQty", "FinInstrmNm", "OptnTp"}
    missing = sorted(required - set(master.columns))
    if missing:
        raise ValueError(f"NSE contract master missing columns: {missing}")
    master["symbol"] = master["TckrSymb"].astype(str).str.strip().str.upper()
    master["instrument"] = master["FinInstrmNm"].astype(str).str.strip().str.upper()
    master["option_type"] = master["OptnTp"].astype(str).str.strip().str.upper()
    numeric_expiry = pd.to_numeric(master["XpryDt"], errors="coerce")
    if numeric_expiry.notna().mean() > 0.95 and numeric_expiry.dropna().median() > 100_000_000:
        master["expiry"] = pd.to_datetime(numeric_expiry, unit="s", origin="1980-01-01", errors="coerce").dt.normalize()
    else:
        master["expiry"] = pd.to_datetime(master["XpryDt"], errors="coerce", dayfirst=True).dt.normalize()
    master["lot_size"] = pd.to_numeric(master["NewBrdLotQty"], errors="coerce")
    selected = master[
        master.symbol.isin(SYMBOLS)
        & master.instrument.str.contains("OPTSTK", na=False)
        & master.option_type.isin(["CE", "PE"])
        & master.expiry.notna()
        & master.lot_size.gt(0)
    ][["symbol", "expiry", "option_type", "lot_size"]].copy()
    selected["trade_date"] = pd.Timestamp(trade_date)
    selected["source_url"] = source_url
    selected["source_sha256"] = sha256
    return selected.drop_duplicates(["trade_date", "symbol", "expiry", "option_type", "lot_size"])


def load_entry_dates(path: str) -> list[date]:
    frame = pd.read_csv(path)
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    column = next((c for c in ("entry_date", "trade_date", "date") if c in frame.columns), None)
    if column is None:
        raise ValueError("entry-date CSV must contain entry_date, trade_date or date")
    values = pd.to_datetime(frame[column], errors="coerce").dropna().dt.date
    dates = sorted(set(values))
    if not dates:
        raise ValueError("entry-date CSV contains no valid dates")
    too_early = [x.isoformat() for x in dates if x < FIRST_AVAILABLE_DATE]
    if too_early:
        raise ValueError(f"Exact NSE MII contract masters are not available before {FIRST_AVAILABLE_DATE}: {too_early}")
    return dates


def build_session_date_file(underlying_path: str, out_dir: str, start_date: date, end_date: date) -> str:
    frame = pd.read_csv(underlying_path, usecols=["date"])
    dates = pd.to_datetime(frame["date"], errors="coerce").dropna().dt.normalize()
    selected = sorted(set(d for d in dates if pd.Timestamp(start_date) <= d <= pd.Timestamp(end_date)))
    if not selected:
        raise ValueError("No underlying trading sessions in the requested date range")
    if selected[0].date() < FIRST_AVAILABLE_DATE:
        raise ValueError(f"Requested sessions include dates before {FIRST_AVAILABLE_DATE}")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "requested_session_dates.csv"
    pd.DataFrame({"entry_date": [d.date().isoformat() for d in selected]}).to_csv(path, index=False)
    return str(path)


def fetch_entry_lot_sizes(entry_dates_path: str, out_dir: str, *, session: requests.Session | None = None) -> dict:
    dates = load_entry_dates(entry_dates_path)
    own_session = session is None
    session = session or requests.Session()
    session.headers.update(HEADERS)
    rows: list[pd.DataFrame] = []
    missing_dates: list[str] = []
    downloads: list[dict] = []
    try:
        try:
            session.get("https://www.nseindia.com", timeout=20)
        except requests.RequestException:
            pass
        for trade_date in dates:
            token = trade_date.strftime("%d%m%Y")
            url = BASE_URL.format(date=token)
            response = None
            for attempt in range(3):
                try:
                    candidate = session.get(url, timeout=45)
                    if candidate.status_code == 404:
                        response = None
                        break
                    candidate.raise_for_status()
                    response = candidate
                    break
                except requests.RequestException:
                    if attempt == 2:
                        response = None
                    else:
                        time.sleep(1 + attempt)
            if response is None:
                missing_dates.append(trade_date.isoformat())
                continue
            digest = hashlib.sha256(response.content).hexdigest()
            parsed = parse_master(response.content, trade_date, url, digest)
            rows.append(parsed)
            downloads.append({
                "trade_date": trade_date.isoformat(), "url": url,
                "sha256": digest, "selected_rows": int(len(parsed)),
            })
            time.sleep(0.2)
    finally:
        if own_session:
            session.close()

    result = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(
        columns=["symbol", "expiry", "option_type", "lot_size", "trade_date", "source_url", "source_sha256"]
    )
    if not result.empty:
        variants = result.groupby(["trade_date", "symbol", "expiry"]).lot_size.nunique()
        conflicts = variants[variants > 1].rename("lot_size_variants").reset_index()
    else:
        conflicts = pd.DataFrame(columns=["trade_date", "symbol", "expiry", "lot_size_variants"])
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    result.to_csv(out / "entry_date_lot_sizes.csv", index=False)
    conflicts.to_csv(out / "entry_date_lot_size_conflicts.csv", index=False)
    pd.DataFrame({"missing_trade_date": missing_dates}).to_csv(out / "missing_entry_date_contract_masters.csv", index=False)
    report = {
        "source": "NSE daily F&O MII contract master",
        "source_url_pattern": BASE_URL,
        "requested_entry_dates": len(dates),
        "downloaded_entry_dates": len(downloads),
        "missing_entry_dates": missing_dates,
        "symbols": list(SYMBOLS),
        "contract_rows": int(len(result)),
        "conflicting_trade_date_symbol_expiry_keys": int(len(conflicts)),
        "downloads": downloads,
        "coverage_status": "partial" if missing_dates or not conflicts.empty else "complete",
        "limitations": [
            "NSE circular 03/2024 states that daily MII contract files became available from 2024-02-05.",
            "Lot size is taken from the exact trade-date file and expiry; no monthly or current-size substitution is performed.",
            "The contract master establishes contract lot quantity, not broker margin, pledge eligibility or settlement funding.",
        ],
    }
    (out / "entry_date_lot_size_audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--entry-dates")
    source.add_argument("--underlying", help="Underlying CSV; fetch every trading session in the date range")
    parser.add_argument("--start-date", default="2024-12-02")
    parser.add_argument("--end-date", default="2026-12-01")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    entry_dates_path = args.entry_dates
    if args.underlying:
        entry_dates_path = build_session_date_file(
            args.underlying, args.out_dir, date.fromisoformat(args.start_date), date.fromisoformat(args.end_date)
        )
    report = fetch_entry_lot_sizes(entry_dates_path, args.out_dir)
    print(json.dumps(report, indent=2))
    if report["contract_rows"] == 0 or report["missing_entry_dates"]:
        raise SystemExit("Exact-date NSE contract-master coverage is incomplete; see audit output")


if __name__ == "__main__":
    main()
