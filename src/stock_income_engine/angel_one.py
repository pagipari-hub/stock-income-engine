"""Angel One pledge haircut rules from its published risk policy.

The per-scrip category and daily VaR inputs must come from current Angel One /
exchange records. This module derives a conservative haircut; it does not
assign categories or invent VaR values.
"""
from decimal import Decimal
from enum import Enum


class AngelScripCategory(str, Enum):
    BLUE_CHIP = "BLUE_CHIP"
    GOOD = "GOOD"
    AVERAGE = "AVERAGE"
    POOR = "POOR"


def calculate_angel_one_haircut(
    *,
    category: str,
    exchange_var_pct: Decimal,
    angel_var_pct: Decimal,
) -> Decimal:
    """Return the policy haircut percentage or reject ineligible scrips."""
    try:
        parsed_category = AngelScripCategory(category.strip().upper().replace(" ", "_"))
    except (ValueError, AttributeError) as exc:
        raise ValueError("Unknown Angel One scrip category; allocation blocked") from exc

    if exchange_var_pct < 0 or angel_var_pct < 0:
        raise ValueError("VaR percentages cannot be negative")
    if exchange_var_pct >= 100 or angel_var_pct >= 100:
        raise ValueError("VaR percentages must be below 100")

    if parsed_category is AngelScripCategory.POOR:
        raise LookupError("Angel One Poor-category scrips are not accepted as leverage collateral")

    if parsed_category is AngelScripCategory.AVERAGE:
        return max(Decimal("50"), exchange_var_pct, angel_var_pct)

    return max(exchange_var_pct, angel_var_pct)
