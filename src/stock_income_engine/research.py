"""Conservative research-only allocation bounds; never broker margin approval."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_FLOOR
from typing import Iterable

from .reference_data import ReferenceRecord, select_reference


@dataclass(frozen=True)
class ResearchSleeve:
    symbol: str
    price: Decimal
    capital_cap: Decimal
    assumed_cash_reserve: Decimal
    share_budget: Decimal
    maximum_shares: int
    share_cost: Decimal
    unused_cash: Decimal
    planning_haircut_pct: Decimal
    theoretical_collateral_if_all_shares_pledged: Decimal
    pledge_eligibility: str
    option_coverage: str


@dataclass(frozen=True)
class ResearchAllocation:
    as_of: date
    sleeves: tuple[ResearchSleeve, ...]
    total_capital: Decimal
    total_share_cost: Decimal
    total_unused_cash: Decimal
    warnings: tuple[str, ...]


def build_research_allocation(
    *,
    symbols: Iterable[str],
    records: Iterable[ReferenceRecord],
    as_of: date,
    checked_at,
    sleeve_capital: Decimal = Decimal("1000000"),
    planning_haircut_pct: Decimal = Decimal("25"),
    assumed_cash_reserve: Decimal = Decimal("0"),
    price_max_age_days: int = 3,
) -> ResearchAllocation:
    """Calculate a maximum-share research bound using an explicit reserve assumption.

    A zero reserve is a mathematical upper bound only. Proxy haircut is never
    treated as proof of broker eligibility or available margin.
    """
    if sleeve_capital <= 0:
        raise ValueError("sleeve_capital must be positive")
    if assumed_cash_reserve < 0 or assumed_cash_reserve > sleeve_capital:
        raise ValueError("assumed_cash_reserve must be between zero and sleeve_capital")
    if not (Decimal("0") <= planning_haircut_pct < Decimal("100")):
        raise ValueError("planning_haircut_pct must be in [0, 100)")
    record_list = tuple(records)
    sleeves = []
    for symbol in symbols:
        price_ref = select_reference(
            record_list, key="spot_close", symbol=symbol, scope="NSE",
            as_of=as_of, checked_at=checked_at, max_age_days=price_max_age_days,
        )
        price = price_ref.numeric_value()
        if price <= 0:
            raise ValueError(f"{symbol}: spot price must be positive")
        budget = sleeve_capital - assumed_cash_reserve
        shares = int((budget / price).to_integral_value(rounding=ROUND_FLOOR))
        cost = price * shares
        sleeves.append(ResearchSleeve(
            symbol=symbol,
            price=price,
            capital_cap=sleeve_capital,
            assumed_cash_reserve=assumed_cash_reserve,
            share_budget=budget,
            maximum_shares=shares,
            share_cost=cost,
            unused_cash=budget - cost,
            planning_haircut_pct=planning_haircut_pct,
            theoretical_collateral_if_all_shares_pledged=(
                cost * (Decimal("1") - planning_haircut_pct / Decimal("100"))
            ),
            pledge_eligibility="UNVERIFIED — broker confirmation required",
            option_coverage="NOT CALCULATED — exact expiry lot size unavailable",
        ))
    warnings = (
        "RESEARCH ONLY: not a recommendation, order, or broker-approved allocation.",
        "Share counts are upper bounds for the explicitly assumed cash reserve.",
        "Theoretical collateral assumes every purchased share is pledged; those shares then cannot also cover physical delivery.",
        "Planning haircut is a conservative model assumption, not an Angel One haircut.",
        "Pledge eligibility, margin cash, physical-settlement reserve and option lot sizes remain unverified.",
    )
    return ResearchAllocation(
        as_of=as_of,
        sleeves=tuple(sleeves),
        total_capital=sleeve_capital * len(sleeves),
        total_share_cost=sum((x.share_cost for x in sleeves), Decimal("0")),
        total_unused_cash=sum((x.unused_cash for x in sleeves), Decimal("0")),
        warnings=warnings,
    )
