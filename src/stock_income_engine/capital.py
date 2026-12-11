from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR
from typing import Optional


@dataclass(frozen=True)
class ReserveInputs:
    option_margin_cash: Decimal = Decimal("0")
    physical_settlement_reserve: Decimal = Decimal("0")
    operating_buffer: Decimal = Decimal("0")

    @property
    def total(self) -> Decimal:
        values = (self.option_margin_cash, self.physical_settlement_reserve, self.operating_buffer)
        if any(v < 0 for v in values):
            raise ValueError("Cash reserve components cannot be negative")
        return sum(values, Decimal("0"))


@dataclass(frozen=True)
class SleeveInputs:
    symbol: str
    capital_cap: Decimal
    reference_price: Optional[Decimal]
    option_lot_size: Optional[int]
    pledge_haircut_pct: Optional[Decimal]
    reserve: ReserveInputs


@dataclass(frozen=True)
class SleeveAllocation:
    symbol: str
    capital_cap: Decimal
    cash_reserve: Decimal
    share_budget: Decimal
    shares: int
    share_cost: Decimal
    unused_cash: Decimal
    covered_lots: Optional[int]
    covered_shares: Optional[int]
    pledged_collateral_after_haircut: Optional[Decimal]


def allocate_sleeve(inputs: SleeveInputs) -> SleeveAllocation:
    # This sizes a paper portfolio; it is not broker margin approval.
    if inputs.capital_cap <= 0:
        raise ValueError("capital_cap must be positive")
    reserve = inputs.reserve.total
    if reserve > inputs.capital_cap:
        raise ValueError("Cash reserve exceeds the sleeve capital cap")
    if inputs.reference_price is None or inputs.reference_price <= 0:
        raise ValueError("A positive, verified reference_price is required")
    if inputs.pledge_haircut_pct is None:
        raise ValueError("A verified pledge_haircut_pct is required")
    if not (Decimal("0") <= inputs.pledge_haircut_pct < Decimal("100")):
        raise ValueError("pledge_haircut_pct must be in [0, 100)")

    share_budget = inputs.capital_cap - reserve
    shares = int((share_budget / inputs.reference_price).to_integral_value(rounding=ROUND_FLOOR))
    share_cost = inputs.reference_price * shares
    unused_cash = inputs.capital_cap - reserve - share_cost

    covered_lots = None
    covered_shares = None
    if inputs.option_lot_size is not None:
        if inputs.option_lot_size <= 0:
            raise ValueError("option_lot_size must be positive")
        covered_lots = shares // inputs.option_lot_size
        covered_shares = covered_lots * inputs.option_lot_size

    collateral = share_cost * (Decimal("1") - inputs.pledge_haircut_pct / Decimal("100"))
    return SleeveAllocation(
        symbol=inputs.symbol,
        capital_cap=inputs.capital_cap,
        cash_reserve=reserve,
        share_budget=share_budget,
        shares=shares,
        share_cost=share_cost,
        unused_cash=unused_cash,
        covered_lots=covered_lots,
        covered_shares=covered_shares,
        pledged_collateral_after_haircut=collateral,
    )
