#!/usr/bin/env python3
"""Normalize NSE corporate-action feed rows for the covered-call backtest."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd

DIVIDEND_AMOUNT = re.compile(r"(?:rs\.?|re\.?|₹)\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/-)?\s*(?:per|each)\s+(?:equity\s+)?(?:share|sh)\b", re.I)


def normalize_actions(source: str, out_dir: str) -> dict:
    frame = pd.read_csv(source)
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    if "ex_date" not in frame and "exdate" in frame:
        frame["ex_date"] = frame["exdate"]
    required = {"symbol", "ex_date", "subject"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Corporate-action feed missing columns: {missing}")

    frame["symbol"] = frame.symbol.astype(str).str.strip().str.upper()
    frame["ex_date"] = pd.to_datetime(frame.ex_date, errors="coerce").dt.normalize()
    frame["subject"] = frame.subject.fillna("").astype(str)
    if "source_provider" not in frame:
        frame["source_provider"] = "unknown"
    frame["source_provider"] = frame.source_provider.fillna("unknown").astype(str)
    if "series" in frame:
        frame["series"] = frame.series.astype(str).str.strip().str.upper()
        frame = frame[frame.series.eq("EQ")].copy()
    if "action_type" not in frame:
        frame["action_type"] = ""
    if "share_factor" not in frame:
        frame["share_factor"] = pd.NA
    frame["action_type"] = frame.action_type.fillna("").astype(str).str.lower()
    frame["share_factor"] = pd.to_numeric(frame.share_factor, errors="coerce")

    share = frame[
        frame.action_type.isin(["bonus", "split", "consolidation"])
        & frame.share_factor.notna()
        & frame.share_factor.gt(0)
        & frame.ex_date.notna()
    ][["symbol", "ex_date", "share_factor", "action_type", "subject", "source_provider"]].drop_duplicates(
        ["symbol", "ex_date", "share_factor"]
    )

    dividend_mask = frame.subject.str.contains("dividend", case=False, regex=False)
    dividend_rows = frame[dividend_mask & frame.ex_date.notna()].copy()
    dividend_rows["dividend_per_share"] = dividend_rows.subject.str.extract(
        DIVIDEND_AMOUNT, expand=False
    )
    dividend_rows["dividend_per_share"] = pd.to_numeric(
        dividend_rows.dividend_per_share, errors="coerce"
    )
    parsed_dividends = dividend_rows.dropna(subset=["dividend_per_share"])[
        ["symbol", "ex_date", "dividend_per_share", "subject"]
    ].drop_duplicates(["symbol", "ex_date", "dividend_per_share"])
    unparsed_dividends = dividend_rows[
        dividend_rows.dividend_per_share.isna()
    ][["symbol", "ex_date", "subject", "source_provider"]]

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    share.to_csv(out / "share_actions.csv", index=False)
    parsed_dividends.to_csv(out / "dividends.csv", index=False)
    unparsed_dividends.to_csv(out / "unparsed_dividend_actions.csv", index=False)
    report = {
        "source_rows": int(len(frame)),
        "share_unit_actions": int(len(share)),
        "parsed_dividend_events": int(len(parsed_dividends)),
        "unparsed_dividend_events": int(len(unparsed_dividends)),
        "dividend_amount_parser": "Extracts an explicit Rs./₹ amount only when followed by per/each share; percentage declarations and face-value amounts remain unparsed.",
        "limitations": [
            "Unparsed dividend subjects require review and are not included in dividend returns.",
            "Only NSE EQ series bonus, split and consolidation events with a parsed share factor are applied.",
            "The corporate-action feed source and raw subject are retained in the source archive for audit.",
        ],
    }
    (out / "corporate_action_normalization.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(normalize_actions(args.input, args.out_dir), indent=2))


if __name__ == "__main__":
    main()
