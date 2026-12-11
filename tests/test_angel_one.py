from decimal import Decimal
import pytest

from stock_income_engine.angel_one import calculate_angel_one_haircut


def test_blue_chip_uses_higher_var():
    assert calculate_angel_one_haircut(
        category="BLUE_CHIP", exchange_var_pct=Decimal("12"),
        angel_var_pct=Decimal("15"),
    ) == Decimal("15")


def test_good_accepts_higher_angel_prescribed_var():
    assert calculate_angel_one_haircut(
        category="Good", exchange_var_pct=Decimal("14"),
        angel_var_pct=Decimal("17"),
    ) == Decimal("17")


def test_average_has_fifty_percent_floor():
    assert calculate_angel_one_haircut(
        category="Average", exchange_var_pct=Decimal("12"),
        angel_var_pct=Decimal("15"),
    ) == Decimal("50")


def test_average_uses_var_above_fifty():
    assert calculate_angel_one_haircut(
        category="Average", exchange_var_pct=Decimal("55"),
        angel_var_pct=Decimal("60"),
    ) == Decimal("60")


def test_poor_category_is_not_pledge_eligible():
    with pytest.raises(LookupError, match="Poor-category"):
        calculate_angel_one_haircut(
            category="Poor", exchange_var_pct=Decimal("12"),
            angel_var_pct=Decimal("15"),
        )


def test_unknown_category_and_invalid_var_fail_closed():
    with pytest.raises(ValueError, match="Unknown"):
        calculate_angel_one_haircut(
            category="UNKNOWN", exchange_var_pct=Decimal("12"),
            angel_var_pct=Decimal("15"),
        )
    with pytest.raises(ValueError, match="below 100"):
        calculate_angel_one_haircut(
            category="Good", exchange_var_pct=Decimal("100"),
            angel_var_pct=Decimal("15"),
        )
