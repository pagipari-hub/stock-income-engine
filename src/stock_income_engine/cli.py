import argparse
import json
from decimal import Decimal
from pathlib import Path

from .capital import ReserveInputs, SleeveInputs, allocate_sleeve


def main() -> None:
    parser = argparse.ArgumentParser(description="Stock Income Engine capital allocator")
    parser.add_argument("--config", required=True, help="Path to portfolio JSON config")
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    rc = config["cash_reserve"]
    reserve = ReserveInputs(
        option_margin_cash=Decimal(str(rc["option_margin_cash"])),
        physical_settlement_reserve=Decimal(str(rc["physical_settlement_reserve"])),
        operating_buffer=Decimal(str(rc["operating_buffer"])),
    )
    for item in config["sleeves"]:
        if any(item[k] is None for k in ("reference_price", "option_lot_size", "pledge_haircut_pct")):
            print(f'{item["symbol"]}: BLOCKED — verified price, lot size and haircut required')
            continue
        result = allocate_sleeve(SleeveInputs(
            symbol=item["symbol"],
            capital_cap=Decimal(str(config["sleeve_capital"])),
            reference_price=Decimal(str(item["reference_price"])),
            option_lot_size=int(item["option_lot_size"]),
            pledge_haircut_pct=Decimal(str(item["pledge_haircut_pct"])),
            reserve=reserve,
        ))
        print(
            f"{result.symbol}: shares={result.shares}, share_cost={result.share_cost}, "
            f"cash_reserve={result.cash_reserve}, unused_cash={result.unused_cash}, "
            f"covered_lots={result.covered_lots}, "
            f"post_haircut_collateral={result.pledged_collateral_after_haircut}"
        )


if __name__ == "__main__":
    main()
