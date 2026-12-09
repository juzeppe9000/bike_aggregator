"""Unit tests for Portugal shipping calculation rules."""

from app.adapters.base import CartItemForShipping, calculate_shipping_from_rule
from app.config import ShippingRuleConfig


def test_empty_cart_shipping_is_zero() -> None:
    rule = ShippingRuleConfig(model="flat_rate", base_rate_eur=11.99, bulky_surcharge_eur=20.0)
    est = calculate_shipping_from_rule("bike_components", rule, [])
    assert est.cost_eur == 0.0
    assert est.is_bulky_applied is False


def test_flat_rate_with_and_without_bulky_surcharge() -> None:
    rule = ShippingRuleConfig(model="flat_rate", base_rate_eur=9.99, bulky_surcharge_eur=20.0)
    std_items = [CartItemForShipping(slot_id=1, quantity=2, unit_price_eur=25.0, is_bulky=False)]
    est_std = calculate_shipping_from_rule("bike_discount", rule, std_items)
    assert est_std.cost_eur == 9.99
    assert est_std.is_bulky_applied is False

    bulky_items = std_items + [CartItemForShipping(slot_id=2, quantity=1, unit_price_eur=150.0, is_bulky=True)]
    est_bulky = calculate_shipping_from_rule("bike_discount", rule, bulky_items)
    assert est_bulky.cost_eur == 29.99
    assert est_bulky.is_bulky_applied is True


def test_tiered_threshold_bike24_rule() -> None:
    rule = ShippingRuleConfig(
        model="tiered_threshold",
        base_rate_eur=9.99,
        threshold_eur=250.0,
        above_threshold_rate_eur=6.99,
        bulky_surcharge_eur=20.0,
    )
    below = [CartItemForShipping(slot_id=1, quantity=2, unit_price_eur=100.0, is_bulky=False)]
    est_below = calculate_shipping_from_rule("bike24", rule, below)
    assert est_below.cost_eur == 9.99

    at_threshold = [CartItemForShipping(slot_id=1, quantity=1, unit_price_eur=250.0, is_bulky=False)]
    est_above = calculate_shipping_from_rule("bike24", rule, at_threshold)
    assert est_above.cost_eur == 6.99


def test_weight_range_bikeinn_rule() -> None:
    rule = ShippingRuleConfig(
        model="weight_range",
        base_rate_eur=5.99,
        max_rate_eur=9.99,
        bulky_surcharge_eur=15.0,
    )
    items = [CartItemForShipping(slot_id=1, quantity=1, unit_price_eur=35.0, is_bulky=False)]
    est = calculate_shipping_from_rule("bikeinn", rule, items)
    assert est.cost_eur == 5.99
    assert est.min_cost_eur == 5.99
    assert est.max_cost_eur == 9.99
    assert est.is_estimated_range is True

    bulky = [CartItemForShipping(slot_id=1, quantity=1, unit_price_eur=300.0, is_bulky=True)]
    est_bulky = calculate_shipping_from_rule("bikeinn", rule, bulky)
    assert est_bulky.cost_eur == 20.99
    assert est_bulky.min_cost_eur == 20.99
    assert est_bulky.max_cost_eur == 24.99
    assert est_bulky.is_bulky_applied is True
