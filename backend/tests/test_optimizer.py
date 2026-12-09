"""Unit tests for single-store comparison and Smart Split-Cart Optimizer."""

from app.config import ShippingRuleConfig
from app.services.optimizer import (
    OptimizerOffer,
    OptimizerSlot,
    OptimizerStoreConfig,
    optimize_cart,
)


def _stores() -> list[OptimizerStoreConfig]:
    return [
        OptimizerStoreConfig(
            store_id="bikeinn",
            name="Bikeinn",
            shipping_rule=ShippingRuleConfig(
                model="weight_range", base_rate_eur=5.99, max_rate_eur=9.99, bulky_surcharge_eur=15.0
            ),
        ),
        OptimizerStoreConfig(
            store_id="bike24",
            name="Bike24",
            shipping_rule=ShippingRuleConfig(
                model="tiered_threshold",
                base_rate_eur=9.99,
                threshold_eur=250.0,
                above_threshold_rate_eur=6.99,
                bulky_surcharge_eur=20.0,
            ),
        ),
        OptimizerStoreConfig(
            store_id="bike_discount",
            name="Bike-Discount",
            shipping_rule=ShippingRuleConfig(
                model="flat_rate", base_rate_eur=9.99, bulky_surcharge_eur=20.0
            ),
        ),
        OptimizerStoreConfig(
            store_id="bike_components",
            name="Bike-Components",
            shipping_rule=ShippingRuleConfig(
                model="flat_rate", base_rate_eur=11.99, bulky_surcharge_eur=0.0
            ),
        ),
    ]


def _offer(store_id: str, price: float | None, in_stock: bool | None = True, status: str = "pinned") -> OptimizerOffer:
    return OptimizerOffer(
        store_id=store_id,
        status=status,
        unit_price_eur=price,
        in_stock=in_stock,
        product_title=f"Item @ {store_id}",
    )


def test_single_store_wins_when_second_shipping_exceeds_item_savings() -> None:
    slots = [
        OptimizerSlot(
            slot_id=1,
            label="Chain",
            quantity=1,
            offers={
                "bike24": _offer("bike24", 29.00),
                "bike_discount": _offer("bike_discount", 28.00),
            },
        ),
        OptimizerSlot(
            slot_id=2,
            label="Cassette",
            quantity=1,
            offers={
                "bike24": _offer("bike24", 55.00),
                "bike_discount": _offer("bike_discount", 60.00),
            },
        ),
    ]
    res = optimize_cart(cart_id=1, slots=slots, stores=_stores(), max_stores=None)
    assert res.best_single_store is not None
    assert res.best_single_store.store_id == "bike24"
    assert res.best_single_store.turnkey_total_eur == 93.99  # 84 + 9.99
    assert res.optimal_split is not None
    # Splitting saves €1 on chain but costs €9.99 extra shipping, so 1 store wins
    assert res.optimal_split.stores_used == ["bike24"]
    assert res.optimal_split.turnkey_total_eur == 93.99
    assert res.optimal_split.savings_vs_best_single_store_eur == 0.0


def test_two_store_split_beats_single_store_and_reports_savings() -> None:
    slots = [
        OptimizerSlot(
            slot_id=1,
            label="Power Meter",
            quantity=1,
            offers={
                "bike24": _offer("bike24", 350.00),
                "bike_discount": _offer("bike_discount", 300.00),
            },
        ),
        OptimizerSlot(
            slot_id=2,
            label="GPS Computer",
            quantity=1,
            offers={
                "bike24": _offer("bike24", 210.00),
                "bike_discount": _offer("bike_discount", 260.00),
            },
        ),
    ]
    res = optimize_cart(cart_id=2, slots=slots, stores=_stores(), max_stores=2)
    assert res.best_single_store is not None
    # Bike24 single: 560 + 6.99 = 566.99; Bike-Discount single: 560 + 9.99 = 569.99
    assert res.best_single_store.store_id == "bike24"
    assert res.best_single_store.turnkey_total_eur == 566.99

    assert res.optimal_split is not None
    # Split: Power meter @ bike_discount (300 + 9.99) + GPS @ bike24 (210 + 9.99) = 529.98
    assert sorted(res.optimal_split.stores_used) == ["bike24", "bike_discount"]
    assert res.optimal_split.turnkey_total_eur == 529.98
    assert res.optimal_split.savings_vs_best_single_store_eur == 37.01


def test_max_stores_toggle_1_vs_2_vs_any() -> None:
    slots = [
        OptimizerSlot(
            slot_id=1,
            label="Part A",
            quantity=1,
            offers={
                "bikeinn": _offer("bikeinn", 50.00),
                "bike24": _offer("bike24", 80.00),
                "bike_discount": _offer("bike_discount", 85.00),
            },
        ),
        OptimizerSlot(
            slot_id=2,
            label="Part B",
            quantity=1,
            offers={
                "bikeinn": _offer("bikeinn", 90.00),
                "bike24": _offer("bike24", 45.00),
                "bike_discount": _offer("bike_discount", 95.00),
            },
        ),
        OptimizerSlot(
            slot_id=3,
            label="Part C",
            quantity=1,
            offers={
                "bikeinn": _offer("bikeinn", 100.00),
                "bike24": _offer("bike24", 100.00),
                "bike_discount": _offer("bike_discount", 40.00),
            },
        ),
    ]
    r1 = optimize_cart(cart_id=3, slots=slots, stores=_stores(), max_stores=1)
    r2 = optimize_cart(cart_id=3, slots=slots, stores=_stores(), max_stores=2)
    r_any = optimize_cart(cart_id=3, slots=slots, stores=_stores(), max_stores=None)

    assert r1.optimal_split is not None
    assert len(r1.optimal_split.stores_used) == 1
    assert r2.optimal_split is not None
    assert len(r2.optimal_split.stores_used) == 2
    assert r_any.optimal_split is not None
    assert len(r_any.optimal_split.stores_used) == 3
    assert r_any.optimal_split.turnkey_total_eur < r2.optimal_split.turnkey_total_eur < r1.optimal_split.turnkey_total_eur


def test_threshold_crossing_bike24_optimality() -> None:
    """Buying a slightly pricier item on Bike24 pushes subtotal >= 250, dropping shipping from 9.99 to 6.99."""
    slots = [
        OptimizerSlot(
            slot_id=1,
            label="Wheelset",
            quantity=1,
            offers={
                "bike24": _offer("bike24", 230.00),
                "bike_discount": _offer("bike_discount", 280.00),
            },
        ),
        OptimizerSlot(
            slot_id=2,
            label="Tires x2",
            quantity=1,
            offers={
                "bike24": _offer("bike24", 25.00),
                # €20 on bike_discount looks €5 cheaper, but would cost €9.99 extra shipping AND keep bike24 at €9.99
                # Wait: even more subtly, compare against bike24 single vs split when bike_discount is €16
                "bike_discount": _offer("bike_discount", 16.00),
            },
        ),
    ]
    res = optimize_cart(cart_id=4, slots=slots, stores=_stores(), max_stores=None)
    assert res.optimal_split is not None
    # Bike24 single: 230 + 25 = 255 >= 250 -> shipping 6.99 -> turnkey 261.99
    # Split (Wheelset @ bike24 230 + 9.99, Tires @ bike_discount 16 + 9.99) = 265.98 (worse!)
    assert res.optimal_split.stores_used == ["bike24"]
    assert res.optimal_split.turnkey_total_eur == 261.99


def test_bulky_surcharge_and_manual_shipping_override() -> None:
    slots = [
        OptimizerSlot(
            slot_id=1,
            label="Trainer",
            quantity=1,
            is_bulky=True,
            offers={
                "bike_discount": _offer("bike_discount", 400.00),
                "bike_components": _offer("bike_components", 408.00),
            },
        ),
    ]
    # Bike-Components has €0 bulky surcharge (flat €11.99 -> €419.99) vs Bike-Discount (€9.99 + €20 = €29.99 -> €429.99)
    res = optimize_cart(cart_id=5, slots=slots, stores=_stores(), max_stores=None)
    assert res.optimal_split is not None
    assert res.optimal_split.stores_used == ["bike_components"]
    assert res.optimal_split.turnkey_total_eur == 419.99

    # Now apply a manual €5.00 shipping override on bike_discount -> €405.00 wins
    stores_override = _stores()
    for st in stores_override:
        if st.store_id == "bike_discount":
            st.override_shipping_eur = 5.00
            st.override_note = "Promo code"
    res2 = optimize_cart(cart_id=5, slots=slots, stores=stores_override, max_stores=None)
    assert res2.optimal_split is not None
    assert res2.optimal_split.stores_used == ["bike_discount"]
    assert res2.optimal_split.turnkey_total_eur == 405.00
    assert res2.optimal_split.store_groups[0].shipping_is_override is True


def test_missing_and_out_of_stock_flagging_and_skipped_slots() -> None:
    slots = [
        OptimizerSlot(
            slot_id=1,
            label="Chain",
            quantity=2,
            offers={
                "bikeinn": _offer("bikeinn", 25.00, in_stock=True),
                "bike24": _offer("bike24", 24.00, in_stock=False),
            },
        ),
        OptimizerSlot(
            slot_id=2,
            label="Skipped Accessory",
            quantity=1,
            offers={
                "bikeinn": _offer("bikeinn", None, status="skipped"),
                "bike24": _offer("bike24", None, status="skipped"),
                "bike_discount": _offer("bike_discount", None, status="skipped"),
                "bike_components": _offer("bike_components", None, status="skipped"),
            },
        ),
    ]
    res = optimize_cart(cart_id=6, slots=slots, stores=_stores(), require_in_stock=True)
    assert res.skipped_slot_ids == [2]
    assert res.active_slot_ids == [1]

    b24 = next(s for s in res.single_store_options if s.store_id == "bike24")
    assert b24.out_of_stock_slot_ids == [1]
    assert b24.is_complete is False

    # Because bike24 is OOS, optimal_split chooses bikeinn (in stock)
    assert res.optimal_split is not None
    assert res.optimal_split.stores_used == ["bikeinn"]
    assert res.optimal_split.turnkey_total_eur == 55.99  # 2*25 + 5.99

    # With require_in_stock=False, bike24 can be considered
    res_allow_oos = optimize_cart(cart_id=6, slots=slots, stores=_stores(), require_in_stock=False)
    assert res_allow_oos.best_single_store is not None
    assert res_allow_oos.best_single_store.store_id == "bikeinn"  # 55.99 < 48 + 9.99 = 57.99
