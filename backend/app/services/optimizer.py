"""Single-store comparison and Smart Split-Cart Optimizer."""

from __future__ import annotations

import itertools
from typing import Iterable

from pydantic import BaseModel, Field

from app.adapters.base import (
    CartItemForShipping,
    ShippingEstimate,
    calculate_shipping_from_rule,
)
from app.config import ShippingRuleConfig


class OptimizerOffer(BaseModel):
    store_id: str
    status: str  # pinned | unavailable | skipped
    unit_price_eur: float | None = None
    in_stock: bool | None = None
    stock_text: str | None = None
    product_title: str | None = None
    variant_label: str | None = None
    product_url: str | None = None


class OptimizerSlot(BaseModel):
    slot_id: int
    label: str
    quantity: int = Field(default=1, ge=1)
    is_bulky: bool = False
    offers: dict[str, OptimizerOffer] = Field(default_factory=dict)


class OptimizerStoreConfig(BaseModel):
    store_id: str
    name: str
    shipping_rule: ShippingRuleConfig
    override_shipping_eur: float | None = None
    override_note: str | None = None


class SingleStoreSummary(BaseModel):
    store_id: str
    store_name: str
    items_subtotal_eur: float
    shipping: ShippingEstimate
    shipping_is_override: bool = False
    turnkey_total_eur: float
    matched_slot_ids: list[int] = Field(default_factory=list)
    missing_slot_ids: list[int] = Field(default_factory=list)
    out_of_stock_slot_ids: list[int] = Field(default_factory=list)
    is_complete: bool = False


class SplitAssignmentItem(BaseModel):
    slot_id: int
    slot_label: str
    store_id: str
    quantity: int
    is_bulky: bool
    unit_price_eur: float
    line_total_eur: float
    product_title: str | None = None
    variant_label: str | None = None
    product_url: str | None = None
    in_stock: bool | None = None


class SplitStoreGroup(BaseModel):
    store_id: str
    store_name: str
    items_subtotal_eur: float
    shipping: ShippingEstimate
    shipping_is_override: bool = False
    store_total_eur: float
    items: list[SplitAssignmentItem] = Field(default_factory=list)


class SplitPlanSummary(BaseModel):
    stores_used: list[str] = Field(default_factory=list)
    items_subtotal_eur: float
    shipping_total_eur: float
    turnkey_total_eur: float
    has_estimated_shipping_range: bool = False
    shipping_min_total_eur: float
    shipping_max_total_eur: float
    store_groups: list[SplitStoreGroup] = Field(default_factory=list)
    assignments: list[SplitAssignmentItem] = Field(default_factory=list)
    savings_vs_best_single_store_eur: float | None = None
    savings_pct: float | None = None


class CartOptimizationResult(BaseModel):
    cart_id: int
    max_stores: int | None = None
    require_in_stock: bool = True
    active_slot_ids: list[int] = Field(default_factory=list)
    skipped_slot_ids: list[int] = Field(default_factory=list)
    unfulfillable_slot_ids: list[int] = Field(default_factory=list)
    single_store_options: list[SingleStoreSummary] = Field(default_factory=list)
    best_single_store: SingleStoreSummary | None = None
    optimal_split: SplitPlanSummary | None = None


def compute_store_shipping(
    store_cfg: OptimizerStoreConfig,
    items: list[CartItemForShipping],
) -> tuple[ShippingEstimate, bool]:
    """Return (ShippingEstimate, is_override) for items assigned to a store."""
    if not items:
        return (
            ShippingEstimate(
                store_id=store_cfg.store_id,
                cost_eur=0.0,
                min_cost_eur=0.0,
                max_cost_eur=0.0,
                is_estimated_range=False,
                is_bulky_applied=False,
                rule_model=store_cfg.shipping_rule.model,
                notes="No items assigned.",
            ),
            False,
        )
    if store_cfg.override_shipping_eur is not None:
        val = round(store_cfg.override_shipping_eur, 2)
        return (
            ShippingEstimate(
                store_id=store_cfg.store_id,
                cost_eur=val,
                min_cost_eur=val,
                max_cost_eur=val,
                is_estimated_range=False,
                is_bulky_applied=False,
                rule_model="manual_override",
                notes=store_cfg.override_note or "Manual shipping override",
            ),
            True,
        )
    return calculate_shipping_from_rule(store_cfg.store_id, store_cfg.shipping_rule, items), False


def _is_offer_valid(offer: OptimizerOffer | None, require_in_stock: bool) -> bool:
    if offer is None or offer.status != "pinned" or offer.unit_price_eur is None:
        return False
    if require_in_stock and offer.in_stock is False:
        return False
    return True


def _evaluate_assignment(
    assignment: tuple[str, ...],
    slots: list[OptimizerSlot],
    store_map: dict[str, OptimizerStoreConfig],
) -> tuple[float, float, float, dict[str, list[OptimizerSlot]]]:
    """Compute (turnkey_total, items_total, shipping_total, by_store) for a slot->store tuple."""
    by_store: dict[str, list[OptimizerSlot]] = {}
    items_total = 0.0
    for slot, sid in zip(slots, assignment):
        by_store.setdefault(sid, []).append(slot)
        price = slot.offers[sid].unit_price_eur or 0.0
        items_total += price * slot.quantity

    shipping_total = 0.0
    for sid, store_slots in by_store.items():
        ship_items = [
            CartItemForShipping(
                slot_id=s.slot_id,
                quantity=s.quantity,
                unit_price_eur=s.offers[sid].unit_price_eur or 0.0,
                is_bulky=s.is_bulky,
            )
            for s in store_slots
        ]
        est, _ = compute_store_shipping(store_map[sid], ship_items)
        shipping_total += est.cost_eur

    items_total = round(items_total, 2)
    shipping_total = round(shipping_total, 2)
    return round(items_total + shipping_total, 2), items_total, shipping_total, by_store


def _build_split_plan(
    assignment: tuple[str, ...],
    slots: list[OptimizerSlot],
    store_map: dict[str, OptimizerStoreConfig],
    best_single_store: SingleStoreSummary | None,
) -> SplitPlanSummary:
    total, items_total, shipping_total, by_store = _evaluate_assignment(assignment, slots, store_map)

    store_groups: list[SplitStoreGroup] = []
    all_assignments: list[SplitAssignmentItem] = []
    has_est_range = False
    ship_min_total = 0.0
    ship_max_total = 0.0

    for sid in sorted(by_store.keys()):
        store_slots = by_store[sid]
        store_cfg = store_map[sid]
        group_items: list[SplitAssignmentItem] = []
        ship_items: list[CartItemForShipping] = []
        group_subtotal = 0.0

        for s in store_slots:
            offer = s.offers[sid]
            unit_p = round(offer.unit_price_eur or 0.0, 2)
            line_p = round(unit_p * s.quantity, 2)
            group_subtotal += line_p
            ship_items.append(
                CartItemForShipping(
                    slot_id=s.slot_id,
                    quantity=s.quantity,
                    unit_price_eur=unit_p,
                    is_bulky=s.is_bulky,
                )
            )
            item_obj = SplitAssignmentItem(
                slot_id=s.slot_id,
                slot_label=s.label,
                store_id=sid,
                quantity=s.quantity,
                is_bulky=s.is_bulky,
                unit_price_eur=unit_p,
                line_total_eur=line_p,
                product_title=offer.product_title,
                variant_label=offer.variant_label,
                product_url=offer.product_url,
                in_stock=offer.in_stock,
            )
            group_items.append(item_obj)
            all_assignments.append(item_obj)

        group_subtotal = round(group_subtotal, 2)
        est, is_override = compute_store_shipping(store_cfg, ship_items)
        if est.is_estimated_range:
            has_est_range = True
            ship_min_total += est.min_cost_eur if est.min_cost_eur is not None else est.cost_eur
            ship_max_total += est.max_cost_eur if est.max_cost_eur is not None else est.cost_eur
        else:
            ship_min_total += est.cost_eur
            ship_max_total += est.cost_eur

        store_groups.append(
            SplitStoreGroup(
                store_id=sid,
                store_name=store_cfg.name,
                items_subtotal_eur=group_subtotal,
                shipping=est,
                shipping_is_override=is_override,
                store_total_eur=round(group_subtotal + est.cost_eur, 2),
                items=group_items,
            )
        )

    savings_eur: float | None = None
    savings_pct: float | None = None
    if best_single_store is not None:
        savings_eur = round(best_single_store.turnkey_total_eur - total, 2)
        if best_single_store.turnkey_total_eur > 0:
            savings_pct = round((savings_eur / best_single_store.turnkey_total_eur) * 100.0, 2)

    all_assignments.sort(key=lambda x: x.slot_id)
    return SplitPlanSummary(
        stores_used=sorted(by_store.keys()),
        items_subtotal_eur=items_total,
        shipping_total_eur=shipping_total,
        turnkey_total_eur=total,
        has_estimated_shipping_range=has_est_range,
        shipping_min_total_eur=round(ship_min_total, 2),
        shipping_max_total_eur=round(ship_max_total, 2),
        store_groups=store_groups,
        assignments=all_assignments,
        savings_vs_best_single_store_eur=savings_eur,
        savings_pct=savings_pct,
    )


def _solve_exact(
    slots: list[OptimizerSlot],
    valid_stores_per_slot: list[list[str]],
    store_map: dict[str, OptimizerStoreConfig],
    max_stores: int | None,
) -> tuple[str, ...] | None:
    """Exact branch-and-bound search over slot->store assignments."""
    n = len(slots)
    if n == 0:
        return None

    # Precompute min possible line total per slot for admissible lower bound
    min_line = [
        min((slots[i].offers[sid].unit_price_eur or 0.0) * slots[i].quantity for sid in valid_stores_per_slot[i])
        for i in range(n)
    ]
    suffix_min = [0.0] * (n + 1)
    for i in range(n - 1, -1, -1):
        suffix_min[i] = suffix_min[i + 1] + min_line[i]

    # Order choices per slot by cheapest line price first for strong upper bound early
    ordered_choices = [
        sorted(
            valid_stores_per_slot[i],
            key=lambda sid: (slots[i].offers[sid].unit_price_eur or 0.0) * slots[i].quantity,
        )
        for i in range(n)
    ]

    best_total = float("inf")
    best_assignment: tuple[str, ...] | None = None
    best_store_count = 10**9
    current = [""] * n
    used_counts: dict[str, int] = {}

    def backtrack(idx: int, items_acc: float) -> None:
        nonlocal best_total, best_assignment, best_store_count
        if items_acc + suffix_min[idx] > best_total + 1e-9:
            return
        if idx == n:
            cand = tuple(current)
            total, _, _, by_store = _evaluate_assignment(cand, slots, store_map)
            scount = len(by_store)
            if total < best_total - 1e-9 or (abs(total - best_total) <= 1e-9 and scount < best_store_count):
                best_total = total
                best_assignment = cand
                best_store_count = scount
            return

        slot = slots[idx]
        for sid in ordered_choices[idx]:
            is_new_store = used_counts.get(sid, 0) == 0
            if max_stores is not None and is_new_store and len(used_counts) >= max_stores:
                continue
            current[idx] = sid
            used_counts[sid] = used_counts.get(sid, 0) + 1
            line_price = (slot.offers[sid].unit_price_eur or 0.0) * slot.quantity
            backtrack(idx + 1, items_acc + line_price)
            used_counts[sid] -= 1
            if used_counts[sid] == 0:
                del used_counts[sid]

    backtrack(0, 0.0)
    return best_assignment


def _solve_heuristic_subsets(
    slots: list[OptimizerSlot],
    valid_stores_per_slot: list[list[str]],
    store_map: dict[str, OptimizerStoreConfig],
    max_stores: int | None,
) -> tuple[str, ...] | None:
    """Subset enumeration + 1-move local improvement for large carts."""
    all_store_ids = sorted(store_map.keys())
    cap = min(len(all_store_ids), max_stores) if max_stores is not None else len(all_store_ids)
    valid_sets = [set(v) for v in valid_stores_per_slot]

    best_total = float("inf")
    best_assignment: tuple[str, ...] | None = None

    for k in range(1, cap + 1):
        for subset in itertools.combinations(all_store_ids, k):
            subset_set = set(subset)
            if not all(vs & subset_set for vs in valid_sets):
                continue

            # Initial greedy assignment inside subset
            current = [
                min(
                    (sid for sid in valid_stores_per_slot[i] if sid in subset_set),
                    key=lambda sid: (slots[i].offers[sid].unit_price_eur or 0.0) * slots[i].quantity,
                )
                for i in range(len(slots))
            ]
            cur_total, _, _, _ = _evaluate_assignment(tuple(current), slots, store_map)

            # Threshold-aware 1-move coordinate descent
            improved = True
            while improved:
                improved = False
                for i in range(len(slots)):
                    orig = current[i]
                    for alt in valid_stores_per_slot[i]:
                        if alt not in subset_set or alt == orig:
                            continue
                        current[i] = alt
                        cand_total, _, _, _ = _evaluate_assignment(tuple(current), slots, store_map)
                        if cand_total < cur_total - 1e-9:
                            cur_total = cand_total
                            improved = True
                            break
                        current[i] = orig

            if cur_total < best_total - 1e-9:
                best_total = cur_total
                best_assignment = tuple(current)

    return best_assignment


def optimize_cart(
    cart_id: int,
    slots: Iterable[OptimizerSlot],
    stores: Iterable[OptimizerStoreConfig],
    max_stores: int | None = None,
    require_in_stock: bool = True,
) -> CartOptimizationResult:
    """Compute single-store turnkey totals and the optimal multi-store split."""
    slot_list = list(slots)
    store_list = list(stores)
    store_map = {s.store_id: s for s in store_list}

    active_slots: list[OptimizerSlot] = []
    skipped_slot_ids: list[int] = []
    for slot in slot_list:
        statuses = [slot.offers.get(sid).status if sid in slot.offers else None for sid in store_map]
        # Skip slot from optimization only if explicitly marked skipped across every configured store
        if statuses and all(st == "skipped" for st in statuses):
            skipped_slot_ids.append(slot.slot_id)
        else:
            active_slots.append(slot)

    # Single-store comparison table across all enabled stores
    single_store_options: list[SingleStoreSummary] = []
    for store_cfg in store_list:
        sid = store_cfg.store_id
        matched_ids: list[int] = []
        missing_ids: list[int] = []
        oos_ids: list[int] = []
        ship_items: list[CartItemForShipping] = []
        subtotal = 0.0

        for slot in active_slots:
            offer = slot.offers.get(sid)
            if offer is not None and offer.status == "pinned" and offer.unit_price_eur is not None:
                matched_ids.append(slot.slot_id)
                unit_p = round(offer.unit_price_eur, 2)
                subtotal += unit_p * slot.quantity
                ship_items.append(
                    CartItemForShipping(
                        slot_id=slot.slot_id,
                        quantity=slot.quantity,
                        unit_price_eur=unit_p,
                        is_bulky=slot.is_bulky,
                    )
                )
                if offer.in_stock is False:
                    oos_ids.append(slot.slot_id)
            else:
                missing_ids.append(slot.slot_id)

        subtotal = round(subtotal, 2)
        est, is_override = compute_store_shipping(store_cfg, ship_items)
        is_complete = (
            len(active_slots) > 0
            and len(missing_ids) == 0
            and (not require_in_stock or len(oos_ids) == 0)
        )
        single_store_options.append(
            SingleStoreSummary(
                store_id=sid,
                store_name=store_cfg.name,
                items_subtotal_eur=subtotal,
                shipping=est,
                shipping_is_override=is_override,
                turnkey_total_eur=round(subtotal + est.cost_eur, 2),
                matched_slot_ids=matched_ids,
                missing_slot_ids=missing_ids,
                out_of_stock_slot_ids=oos_ids,
                is_complete=is_complete,
            )
        )

    complete_singles = [opt for opt in single_store_options if opt.is_complete]
    best_single_store = (
        min(complete_singles, key=lambda o: (o.turnkey_total_eur, o.store_id))
        if complete_singles
        else None
    )

    # Filter active slots that have at least one valid offer for split optimization
    valid_stores_per_slot: list[list[str]] = []
    fulfillable_slots: list[OptimizerSlot] = []
    unfulfillable_slot_ids: list[int] = []
    for slot in active_slots:
        valid_sids = [
            sid for sid in store_map if _is_offer_valid(slot.offers.get(sid), require_in_stock)
        ]
        if valid_sids:
            fulfillable_slots.append(slot)
            valid_stores_per_slot.append(valid_sids)
        else:
            unfulfillable_slot_ids.append(slot.slot_id)

    optimal_split: SplitPlanSummary | None = None
    if fulfillable_slots and not unfulfillable_slot_ids:
        comb_count = 1
        for choices in valid_stores_per_slot:
            comb_count *= len(choices)
            if comb_count > 50_000:
                break

        if comb_count <= 50_000:
            best_assign = _solve_exact(fulfillable_slots, valid_stores_per_slot, store_map, max_stores)
        else:
            best_assign = _solve_heuristic_subsets(
                fulfillable_slots, valid_stores_per_slot, store_map, max_stores
            )

        if best_assign is not None:
            optimal_split = _build_split_plan(
                best_assign, fulfillable_slots, store_map, best_single_store
            )

    return CartOptimizationResult(
        cart_id=cart_id,
        max_stores=max_stores,
        require_in_stock=require_in_stock,
        active_slot_ids=[s.slot_id for s in active_slots],
        skipped_slot_ids=skipped_slot_ids,
        unfulfillable_slot_ids=unfulfillable_slot_ids,
        single_store_options=single_store_options,
        best_single_store=best_single_store,
        optimal_split=optimal_split,
    )
