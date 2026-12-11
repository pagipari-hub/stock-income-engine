"""Source-driven portfolio allocation with fail-closed reference selection."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable

from .angel_one import calculate_angel_one_haircut
from .capital import ReserveInputs, SleeveAllocation, SleeveInputs, allocate_sleeve
from .reference_data import ReferenceRecord, select_reference


@dataclass(frozen=True)
class PortfolioAllocation:
    as_of: date
    broker_scope: str
    sleeves: tuple[SleeveAllocation, ...]
    portfolio_capital: Decimal
    total_share_cost: Decimal
    total_cash_reserve: Decimal
    total_unused_cash: Decimal


def build_portfolio_allocation(
    config: dict[str, Any],
    records: Iterable[ReferenceRecord],
    *,
    checked_at: datetime,
) -> PortfolioAllocation:
    """Build allocations only from dated NSE and selected-broker references."""
    broker_scope = config.get("broker_scope")
    if broker_scope != "ANGEL_ONE":
        raise LookupError("This milestone is configured for the exact ANGEL_ONE broker scope")

    as_of = date.fromisoformat(config["as_of"])
    option_expiry_raw = config.get("option_expiry")
    if not option_expiry_raw:
        raise LookupError("Set the exact option_expiry before selecting a contract lot size")
    option_expiry = date.fromisoformat(option_expiry_raw)
    if option_expiry <= as_of:
        raise ValueError("option_expiry must be after the allocation as_of date")
    lot_scope = f"NSE_FO:{option_expiry.isoformat()}"
    capital_cap = Decimal(str(config["sleeve_capital"]))
    portfolio_capital = Decimal(str(config["portfolio_capital"]))
    max_age = config["reference_max_age_days"]
    record_list = tuple(records)
    items = config["sleeves"]

    if not items:
        raise ValueError("At least one sleeve is required")
    if capital_cap <= 0 or portfolio_capital <= 0:
        raise ValueError("Capital caps must be positive")
    if capital_cap * len(items) != portfolio_capital:
        raise ValueError("Portfolio capital must equal the sum of all sleeve caps")

    allocations: list[SleeveAllocation] = []
    for item in items:
        symbol = item["symbol"]
        reserve_config = item.get("cash_reserve")
        pledged_shares = item.get("pledged_shares")
        if pledged_shares is None:
            raise LookupError(f"{symbol}: pledged_shares must be explicit; use 0 if none are pledged")
        if not isinstance(reserve_config, dict):
            raise LookupError(f"{symbol}: per-sleeve cash_reserve inputs are required")
        reserve_keys = (
            "option_margin_cash",
            "physical_settlement_reserve",
            "operating_buffer",
        )
        if any(reserve_config.get(key) is None for key in reserve_keys):
            raise LookupError(f"{symbol}: all three cash reserve inputs must be explicit")

        price = select_reference(
            record_list, key="spot_close", symbol=symbol, scope="NSE",
            as_of=as_of, checked_at=checked_at,
            max_age_days=max_age["spot_close"],
        )
        lot = select_reference(
            record_list, key="option_lot_size", symbol=symbol, scope=lot_scope,
            as_of=as_of, checked_at=checked_at,
            max_age_days=max_age["option_lot_size"],
        )
        category = select_reference(
            record_list, key="angel_scrip_category", symbol=symbol, scope=broker_scope,
            as_of=as_of, checked_at=checked_at,
            max_age_days=max_age["angel_scrip_category"],
        )
        exchange_var = select_reference(
            record_list, key="exchange_var_pct", symbol=symbol, scope="NSE",
            as_of=as_of, checked_at=checked_at,
            max_age_days=max_age["exchange_var_pct"],
        )
        angel_var = select_reference(
            record_list, key="angel_var_pct", symbol=symbol, scope=broker_scope,
            as_of=as_of, checked_at=checked_at,
            max_age_days=max_age["angel_var_pct"],
        )

        lot_value = lot.numeric_value()
        if lot_value != lot_value.to_integral_value():
            raise ValueError(f"{symbol}: option lot size must be a whole number")
        haircut = calculate_angel_one_haircut(
            category=category.value,
            exchange_var_pct=exchange_var.numeric_value(),
            angel_var_pct=angel_var.numeric_value(),
        )

        reserve = ReserveInputs(
            option_margin_cash=Decimal(str(reserve_config["option_margin_cash"])),
            physical_settlement_reserve=Decimal(str(reserve_config["physical_settlement_reserve"])),
            operating_buffer=Decimal(str(reserve_config["operating_buffer"])),
        )
        allocations.append(allocate_sleeve(SleeveInputs(
            symbol=symbol,
            capital_cap=capital_cap,
            reference_price=price.numeric_value(),
            option_lot_size=int(lot_value),
            pledge_haircut_pct=haircut,
            reserve=reserve,
            pledged_shares=int(pledged_shares),
        )))

    return PortfolioAllocation(
        as_of=as_of,
        broker_scope=broker_scope,
        sleeves=tuple(allocations),
        portfolio_capital=portfolio_capital,
        total_share_cost=sum((x.share_cost for x in allocations), Decimal("0")),
        total_cash_reserve=sum((x.cash_reserve for x in allocations), Decimal("0")),
        total_unused_cash=sum((x.unused_cash for x in allocations), Decimal("0")),
    )
