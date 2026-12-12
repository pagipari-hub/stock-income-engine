import argparse
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from .allocation import build_portfolio_allocation
from .reference_data import load_reference_records
from .research import build_research_allocation


def main() -> None:
    parser = argparse.ArgumentParser(description="Stock Income Engine capital allocator")
    parser.add_argument("--config", required=True, help="Path to portfolio JSON config")
    parser.add_argument(
        "--research-only", action="store_true",
        help="Print a conservative maximum-share research bound; not broker approval",
    )
    parser.add_argument(
        "--research-reserve", default="0",
        help="Explicit cash reserve per sleeve for research mode (default 0 = upper bound only)",
    )
    parser.add_argument(
        "--planning-haircut", default="25",
        help="Research-only planning haircut percentage (default 25; not Angel One rate)",
    )
    args = parser.parse_args()

    config_path = Path(args.config).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    reference_path = (config_path.parent / config["reference_data_file"]).resolve()
    reference_payload = json.loads(reference_path.read_text(encoding="utf-8"))
    records = load_reference_records(reference_payload["records"])
    checked_at = datetime.now(timezone.utc)

    if args.research_only:
        try:
            result = build_research_allocation(
                symbols=[item["symbol"] for item in config["sleeves"]],
                records=records,
                as_of=date.fromisoformat(config["as_of"]),
                checked_at=checked_at,
                sleeve_capital=Decimal(str(config["sleeve_capital"])),
                planning_haircut_pct=Decimal(args.planning_haircut),
                assumed_cash_reserve=Decimal(args.research_reserve),
                price_max_age_days=config["reference_max_age_days"]["spot_close"],
            )
        except (LookupError, ValueError, KeyError) as exc:
            print(f"RESEARCH ALLOCATION BLOCKED: {exc}")
            raise SystemExit(2) from exc

        print(f"RESEARCH-ONLY allocation upper bound as of {result.as_of}")
        for item in result.sleeves:
            print(
                f"{item.symbol}: price={item.price}, max_shares={item.maximum_shares}, "
                f"share_cost={item.share_cost}, assumed_reserve={item.assumed_cash_reserve}, "
                f"unused_cash={item.unused_cash}, planning_haircut={item.planning_haircut_pct}%, "
                f"theoretical_collateral_if_all_pledged={item.theoretical_collateral_if_all_shares_pledged}, "
                f"pledge={item.pledge_eligibility}, calls={item.option_coverage}"
            )
        print(
            f"PORTFOLIO: capital_ceiling={result.total_capital}, "
            f"share_cost={result.total_share_cost}, unused_cash={result.total_unused_cash}"
        )
        for warning in result.warnings:
            print(f"WARNING: {warning}")
        return

    try:
        result = build_portfolio_allocation(config, records, checked_at=checked_at)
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
