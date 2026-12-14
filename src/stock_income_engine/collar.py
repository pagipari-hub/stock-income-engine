"""Payoff and ownership-ledger primitives for covered-call + protective-put research.

This module is a deterministic expiry-settlement model. It does not select
contracts, estimate executable fills, or place orders. NSE stock-option
physical-settlement, broker funding and charges must be supplied by the caller.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal


@dataclass(frozen=True)
class CollarPosition:
    symbol: str
    shares: int
    share_entry_price: float
    call_strike: float
    call_premium_per_share: float
    put_strike: float
    put_premium_per_share: float
    call_contract_shares: int
    put_contract_shares: int
    allocated_equity: float
    charges: float = 0.0

    def validate(self) -> None:
        if not self.symbol.strip():
            raise ValueError("Symbol is required")
        if self.shares <= 0 or self.call_contract_shares <= 0 or self.put_contract_shares <= 0:
            raise ValueError("Share and contract quantities must be positive")
        if self.shares % self.call_contract_shares:
            raise ValueError("Shares must cover an integer number of call lots")
        if self.put_contract_shares != self.call_contract_shares:
            raise ValueError("Put and call contract share quantities must match for a 1:1 collar")
        if self.shares % self.put_contract_shares:
            raise ValueError("Shares must cover an integer number of put lots")
        for name, value in (
            ("share_entry_price", self.share_entry_price),
            ("call_strike", self.call_strike),
            ("put_strike", self.put_strike),
            ("allocated_equity", self.allocated_equity),
        ):
            if value <= 0:
                raise ValueError(f"{name} must be positive")
        if self.put_strike >= self.call_strike:
            raise ValueError("Protective put strike must be below covered-call strike")
        if self.call_premium_per_share < 0 or self.put_premium_per_share < 0:
            raise ValueError("Option premiums cannot be negative")
        if self.allocated_equity <= 0 or self.charges < 0:
            raise ValueError("Allocated equity must be positive and charges non-negative")


@dataclass(frozen=True)
class CollarSettlement:
    symbol: str
    expiry_spot: float
    shares_before_settlement: int
    shares_after_settlement: int
    call_assigned: bool
    put_exercised: bool
    share_delivery_price: float | None
    settlement_cash_from_shares: float
    call_premium_received: float
    put_premium_paid: float
    put_intrinsic_value_at_expiry: float
    charges: float
    net_option_cashflow: float
    share_pnl_at_settlement: float
    total_pnl: float
    total_return_pct: float
    net_option_income_yield_pct: float
    ownership_status: Literal["RETAINED", "DELIVERED_BY_CALL", "DELIVERED_BY_PUT"]
    automatic_repurchase: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def settle_collar(position: CollarPosition, expiry_spot: float) -> CollarSettlement:
    """Settle a fully matched collar at expiry without automatically reacquiring shares.

    For research economics, a put exercised below its strike delivers the
    covered shares at the put strike. A call assigned above its strike delivers
    shares at the call strike. Otherwise shares remain in the account.
    """
    position.validate()
    if expiry_spot <= 0:
        raise ValueError("Expiry spot must be positive")

    qty = position.shares
    call_assigned = expiry_spot > position.call_strike
    put_exercised = expiry_spot < position.put_strike

    if call_assigned:
        delivery_price = position.call_strike
        share_cash = delivery_price * qty
        shares_after = 0
        ownership = "DELIVERED_BY_CALL"
    elif put_exercised:
        delivery_price = position.put_strike
        share_cash = delivery_price * qty
        shares_after = 0
        ownership = "DELIVERED_BY_PUT"
    else:
        delivery_price = None
        share_cash = 0.0
        shares_after = qty
        ownership = "RETAINED"

    call_credit = position.call_premium_per_share * qty
    put_debit = position.put_premium_per_share * qty
    put_intrinsic = max(position.put_strike - expiry_spot, 0.0) * qty
    # Put intrinsic is realised through the physical share delivery proceeds
    # at the put strike; do not count it again as a separate cash credit.
    net_option_cashflow = call_credit - put_debit - position.charges

    # Economic share result includes the value/proceeds of shares retained or
    # delivered. It is not added again to option cashflow.
    realised_or_marked_share_value = (
        delivery_price * qty if delivery_price is not None else expiry_spot * qty
    )
    share_pnl = (realised_or_marked_share_value - position.share_entry_price * qty)
    total_pnl = share_pnl + call_credit - put_debit - position.charges
    # The put's expiry intrinsic is represented by the put-strike share delivery
    # price above, so it must not be added a second time to total_pnl.
    total_return = total_pnl / position.allocated_equity * 100.0
    net_option_income = call_credit - put_debit - position.charges
    option_yield = net_option_income / position.allocated_equity * 100.0

    return CollarSettlement(
        symbol=position.symbol,
        expiry_spot=float(expiry_spot),
        shares_before_settlement=qty,
        shares_after_settlement=shares_after,
        call_assigned=call_assigned,
        put_exercised=put_exercised,
        share_delivery_price=delivery_price,
        settlement_cash_from_shares=share_cash,
        call_premium_received=call_credit,
        put_premium_paid=put_debit,
        put_intrinsic_value_at_expiry=put_intrinsic,
        charges=position.charges,
        net_option_cashflow=net_option_cashflow,
        share_pnl_at_settlement=share_pnl,
        total_pnl=total_pnl,
        total_return_pct=total_return,
        net_option_income_yield_pct=option_yield,
        ownership_status=ownership,
    )


def monthly_target_amount(allocated_equity: float, target_pct: float = 1.2) -> float:
    """Return the rupee profit target; this is a hurdle, never a trade instruction."""
    if allocated_equity <= 0:
        raise ValueError("Allocated equity must be positive")
    if not 0 < target_pct < 100:
        raise ValueError("Target percentage must be between 0 and 100")
    return allocated_equity * target_pct / 100.0
