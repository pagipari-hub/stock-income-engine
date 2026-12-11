import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from .allocation import build_portfolio_allocation
from .reference_data import load_reference_records


def main() -> None:
    parser = argparse.ArgumentParser(description="Stock Income Engine capital allocator")
    parser.add_argument("--config", required=True, help="Path to portfolio JSON config")
    args = parser.parse_args()

    config_path = Path(args.config).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    reference_path = (config_path.parent / config["reference_data_file"]).resolve()
    reference_payload = json.loads(reference_path.read_text(encoding="utf-8"))
    records = load_reference_records(reference_payload["records"])

    try:
        result = build_portfolio_allocation(
            config, records, checked_at=datetime.now(timezone.utc)
        )
    except (LookupError, ValueError, KeyError) as exc:
        print(f"ALLOCATION BLOCKED: {exc}")
        raise SystemExit(2) from exc

    print(f"Allocation as of {result.as_of}; broker scope: {result.broker_scope}")
    for item in result.sleeves:
        print(
            f"{item.symbol}: shares={item.shares}, share_cost={item.share_cost}, "
            f"cash_reserve={item.cash_reserve}, unused_cash={item.unused_cash}, "
            f"covered_lots={item.covered_lots}, covered_shares={item.covered_shares}, "
            f"post_haircut_collateral={item.pledged_collateral_after_haircut}"
        )
    print(
        f"PORTFOLIO: cap={result.portfolio_capital}, "
        f"share_cost={result.total_share_cost}, "
        f"cash_reserve={result.total_cash_reserve}, "
        f"unused_cash={result.total_unused_cash}"
    )


if __name__ == "__main__":
    main()
