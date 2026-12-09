"""Carts, Cart Slots, Pinned Offers, Shipping Overrides, Price Refresh & Optimizer endpoints."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlmodel import Session, select

from app.config import ShippingRuleConfig
from app.db import get_session, list_all_stores
from app.models import (
    Cart,
    CartCreate,
    CartDetailRead,
    CartPatch,
    CartShippingOverride,
    CartSlot,
    CartSlotCreate,
    CartSlotPatch,
    CartSlotRead,
    CartSummaryRead,
    ShippingOverrideRead,
    ShippingOverrideUpsert,
    SlotOffer,
    SlotOfferRead,
    SlotOfferUpsert,
    Store,
    utcnow,
)
from app.services.optimizer import (
    CartOptimizationResult,
    OptimizerOffer,
    OptimizerSlot,
    OptimizerStoreConfig,
    optimize_cart,
)
from app.services.price_service import CartRefreshResponse, refresh_cart_prices

router = APIRouter(prefix="/api/carts", tags=["carts"])


def _get_cart_or_404(session: Session, cart_id: int) -> Cart:
    cart = session.get(Cart, cart_id)
    if cart is None:
        raise HTTPException(status_code=404, detail=f"Cart {cart_id} not found")
    return cart


def _build_cart_detail(session: Session, cart: Cart) -> CartDetailRead:
    assert cart.id is not None
    slots = list(
        session.exec(
            select(CartSlot).where(CartSlot.cart_id == cart.id).order_by(CartSlot.sort_order, CartSlot.id)
        ).all()
    )
    slot_ids = [s.id for s in slots if s.id is not None]
    offers_by_slot: dict[int, list[SlotOfferRead]] = {}
    if slot_ids:
        all_offers = list(
            session.exec(
                select(SlotOffer).where(SlotOffer.slot_id.in_(slot_ids))  # type: ignore[attr-defined]
            ).all()
        )
        for off in all_offers:
            offers_by_slot.setdefault(off.slot_id, []).append(
                SlotOfferRead(
                    id=off.id or 0,
                    slot_id=off.slot_id,
                    store_id=off.store_id,
                    status=off.status,
                    product_url=off.product_url,
                    product_title=off.product_title,
                    variant_label=off.variant_label,
                    mpn=off.mpn,
                    unit_price_eur=off.unit_price_eur,
                    in_stock=off.in_stock,
                    stock_text=off.stock_text,
                    image_url=off.image_url,
                    vat_included_pt=off.vat_included_pt,
                    last_checked_at=off.last_checked_at,
                )
            )

    overrides = list(
        session.exec(
            select(CartShippingOverride).where(CartShippingOverride.cart_id == cart.id)
        ).all()
    )

    return CartDetailRead(
        id=cart.id,
        name=cart.name,
        description=cart.description,
        created_at=cart.created_at,
        updated_at=cart.updated_at,
        slots=[
            CartSlotRead(
                id=s.id or 0,
                cart_id=s.cart_id,
                label=s.label,
                mpn_or_query=s.mpn_or_query,
                quantity=s.quantity,
                is_bulky=s.is_bulky,
                sort_order=s.sort_order,
                offers=offers_by_slot.get(s.id or 0, []),
            )
            for s in slots
        ],
        shipping_overrides=[
            ShippingOverrideRead(
                id=ov.id or 0,
                cart_id=ov.cart_id,
                store_id=ov.store_id,
                override_shipping_eur=ov.override_shipping_eur,
                note=ov.note,
            )
            for ov in overrides
        ],
    )


@router.get("", response_model=list[CartSummaryRead])
def list_carts(session: Session = Depends(get_session)) -> list[CartSummaryRead]:
    carts = list(session.exec(select(Cart).order_by(Cart.updated_at.desc(), Cart.id.desc())).all())
    out: list[CartSummaryRead] = []
    for cart in carts:
        assert cart.id is not None
        slots = list(session.exec(select(CartSlot).where(CartSlot.cart_id == cart.id)).all())
        out.append(
            CartSummaryRead(
                id=cart.id,
                name=cart.name,
                description=cart.description,
                created_at=cart.created_at,
                updated_at=cart.updated_at,
                slot_count=len(slots),
            )
        )
    return out


@router.post("", response_model=CartDetailRead, status_code=201)
def create_cart(payload: CartCreate, session: Session = Depends(get_session)) -> CartDetailRead:
    now = utcnow()
    cart = Cart(name=payload.name.strip(), description=payload.description, created_at=now, updated_at=now)
    session.add(cart)
    session.commit()
    session.refresh(cart)
    return _build_cart_detail(session, cart)


@router.get("/{cart_id}", response_model=CartDetailRead)
def get_cart(cart_id: int, session: Session = Depends(get_session)) -> CartDetailRead:
    cart = _get_cart_or_404(session, cart_id)
    return _build_cart_detail(session, cart)


@router.patch("/{cart_id}", response_model=CartDetailRead)
def update_cart(
    cart_id: int,
    payload: CartPatch,
    session: Session = Depends(get_session),
) -> CartDetailRead:
    cart = _get_cart_or_404(session, cart_id)
    if payload.name is not None:
        cart.name = payload.name.strip()
    if payload.description is not None:
        cart.description = payload.description
    cart.updated_at = utcnow()
    session.add(cart)
    session.commit()
    session.refresh(cart)
    return _build_cart_detail(session, cart)


@router.delete("/{cart_id}", status_code=204)
def delete_cart(cart_id: int, session: Session = Depends(get_session)) -> None:
    cart = _get_cart_or_404(session, cart_id)
    session.delete(cart)
    session.commit()


@router.post("/{cart_id}/slots", response_model=CartDetailRead, status_code=201)
def add_slot(
    cart_id: int,
    payload: CartSlotCreate,
    session: Session = Depends(get_session),
) -> CartDetailRead:
    cart = _get_cart_or_404(session, cart_id)
    slot = CartSlot(
        cart_id=cart_id,
        label=payload.label.strip(),
        mpn_or_query=payload.mpn_or_query,
        quantity=payload.quantity,
        is_bulky=payload.is_bulky,
        sort_order=payload.sort_order,
    )
    cart.updated_at = utcnow()
    session.add(slot)
    session.add(cart)
    session.commit()
    session.refresh(cart)
    return _build_cart_detail(session, cart)


@router.patch("/{cart_id}/slots/{slot_id}", response_model=CartDetailRead)
def update_slot(
    cart_id: int,
    slot_id: int,
    payload: CartSlotPatch,
    session: Session = Depends(get_session),
) -> CartDetailRead:
    cart = _get_cart_or_404(session, cart_id)
    slot = session.get(CartSlot, slot_id)
    if slot is None or slot.cart_id != cart_id:
        raise HTTPException(status_code=404, detail=f"Slot {slot_id} not found in cart {cart_id}")

    if payload.label is not None:
        slot.label = payload.label.strip()
    if payload.mpn_or_query is not None:
        slot.mpn_or_query = payload.mpn_or_query
    if payload.quantity is not None:
        slot.quantity = payload.quantity
    if payload.is_bulky is not None:
        slot.is_bulky = payload.is_bulky
    if payload.sort_order is not None:
        slot.sort_order = payload.sort_order

    cart.updated_at = utcnow()
    session.add(slot)
    session.add(cart)
    session.commit()
    session.refresh(cart)
    return _build_cart_detail(session, cart)


@router.delete("/{cart_id}/slots/{slot_id}", response_model=CartDetailRead)
def delete_slot(
    cart_id: int,
    slot_id: int,
    session: Session = Depends(get_session),
) -> CartDetailRead:
    cart = _get_cart_or_404(session, cart_id)
    slot = session.get(CartSlot, slot_id)
    if slot is None or slot.cart_id != cart_id:
        raise HTTPException(status_code=404, detail=f"Slot {slot_id} not found in cart {cart_id}")
    session.delete(slot)
    cart.updated_at = utcnow()
    session.add(cart)
    session.commit()
    session.refresh(cart)
    return _build_cart_detail(session, cart)


@router.put("/{cart_id}/slots/{slot_id}/offers/{store_id}", response_model=CartDetailRead)
def upsert_slot_offer(
    cart_id: int,
    slot_id: int,
    store_id: str,
    payload: SlotOfferUpsert,
    session: Session = Depends(get_session),
) -> CartDetailRead:
    cart = _get_cart_or_404(session, cart_id)
    slot = session.get(CartSlot, slot_id)
    if slot is None or slot.cart_id != cart_id:
        raise HTTPException(status_code=404, detail=f"Slot {slot_id} not found in cart {cart_id}")
    if session.get(Store, store_id) is None:
        raise HTTPException(status_code=404, detail=f"Store '{store_id}' not found")

    offer = session.exec(
        select(SlotOffer).where(SlotOffer.slot_id == slot_id, SlotOffer.store_id == store_id)
    ).first()
    now = utcnow()
    if offer is None:
        offer = SlotOffer(slot_id=slot_id, store_id=store_id)

    offer.status = payload.status
    offer.product_url = payload.product_url
    offer.product_title = payload.product_title
    offer.variant_label = payload.variant_label
    offer.mpn = payload.mpn
    offer.unit_price_eur = payload.unit_price_eur
    offer.in_stock = payload.in_stock
    offer.stock_text = payload.stock_text
    offer.image_url = payload.image_url
    offer.vat_included_pt = payload.vat_included_pt
    offer.last_checked_at = now if payload.status == "pinned" else offer.last_checked_at

    cart.updated_at = now
    session.add(offer)
    session.add(cart)
    session.commit()
    session.refresh(cart)
    return _build_cart_detail(session, cart)


@router.delete("/{cart_id}/slots/{slot_id}/offers/{store_id}", response_model=CartDetailRead)
def delete_slot_offer(
    cart_id: int,
    slot_id: int,
    store_id: str,
    session: Session = Depends(get_session),
) -> CartDetailRead:
    cart = _get_cart_or_404(session, cart_id)
    slot = session.get(CartSlot, slot_id)
    if slot is None or slot.cart_id != cart_id:
        raise HTTPException(status_code=404, detail=f"Slot {slot_id} not found in cart {cart_id}")
    offer = session.exec(
        select(SlotOffer).where(SlotOffer.slot_id == slot_id, SlotOffer.store_id == store_id)
    ).first()
    if offer is not None:
        session.delete(offer)
        cart.updated_at = utcnow()
        session.add(cart)
        session.commit()
        session.refresh(cart)
    return _build_cart_detail(session, cart)


@router.put("/{cart_id}/shipping-overrides/{store_id}", response_model=CartDetailRead)
def upsert_shipping_override(
    cart_id: int,
    store_id: str,
    payload: ShippingOverrideUpsert,
    session: Session = Depends(get_session),
) -> CartDetailRead:
    cart = _get_cart_or_404(session, cart_id)
    if session.get(Store, store_id) is None:
        raise HTTPException(status_code=404, detail=f"Store '{store_id}' not found")

    ov = session.exec(
        select(CartShippingOverride).where(
            CartShippingOverride.cart_id == cart_id,
            CartShippingOverride.store_id == store_id,
        )
    ).first()
    if payload.override_shipping_eur is None:
        if ov is not None:
            session.delete(ov)
    else:
        if ov is None:
            ov = CartShippingOverride(cart_id=cart_id, store_id=store_id)
        ov.override_shipping_eur = payload.override_shipping_eur
        ov.note = payload.note
        session.add(ov)

    cart.updated_at = utcnow()
    session.add(cart)
    session.commit()
    session.refresh(cart)
    return _build_cart_detail(session, cart)


@router.delete("/{cart_id}/shipping-overrides/{store_id}", response_model=CartDetailRead)
def delete_shipping_override(
    cart_id: int,
    store_id: str,
    session: Session = Depends(get_session),
) -> CartDetailRead:
    cart = _get_cart_or_404(session, cart_id)
    ov = session.exec(
        select(CartShippingOverride).where(
            CartShippingOverride.cart_id == cart_id,
            CartShippingOverride.store_id == store_id,
        )
    ).first()
    if ov is not None:
        session.delete(ov)
        cart.updated_at = utcnow()
        session.add(cart)
        session.commit()
        session.refresh(cart)
    return _build_cart_detail(session, cart)


@router.post("/{cart_id}/refresh", response_model=CartRefreshResponse)
async def refresh_cart(
    cart_id: int,
    request: Request,
    session: Session = Depends(get_session),
) -> CartRefreshResponse:
    _get_cart_or_404(session, cart_id)
    return await refresh_cart_prices(
        session=session,
        registry=request.app.state.registry,
        cart_id=cart_id,
    )


@router.get("/{cart_id}/optimize", response_model=CartOptimizationResult)
def optimize_cart_endpoint(
    cart_id: int,
    max_stores: int | None = Query(default=None, ge=1, le=10),
    require_in_stock: bool = Query(default=True),
    session: Session = Depends(get_session),
) -> CartOptimizationResult:
    cart = _get_cart_or_404(session, cart_id)
    detail = _build_cart_detail(session, cart)
    override_map = {ov.store_id: ov for ov in detail.shipping_overrides}

    enabled_stores = [s for s in list_all_stores(session) if s.enabled]
    store_configs: list[OptimizerStoreConfig] = []
    for s in enabled_stores:
        try:
            rule = ShippingRuleConfig.model_validate(json.loads(s.shipping_rules_json or "{}"))
        except Exception:
            rule = ShippingRuleConfig()
        ov = override_map.get(s.id)
        store_configs.append(
            OptimizerStoreConfig(
                store_id=s.id,
                name=s.name,
                shipping_rule=rule,
                override_shipping_eur=ov.override_shipping_eur if ov else None,
                override_note=ov.note if ov else None,
            )
        )

    opt_slots: list[OptimizerSlot] = []
    for slot in detail.slots:
        offers_dict = {
            off.store_id: OptimizerOffer(
                store_id=off.store_id,
                status=off.status,
                unit_price_eur=off.unit_price_eur,
                in_stock=off.in_stock,
                stock_text=off.stock_text,
                product_title=off.product_title,
                variant_label=off.variant_label,
                product_url=off.product_url,
            )
            for off in slot.offers
        }
        opt_slots.append(
            OptimizerSlot(
                slot_id=slot.id,
                label=slot.label,
                quantity=slot.quantity,
                is_bulky=slot.is_bulky,
                offers=offers_dict,
            )
        )

    return optimize_cart(
        cart_id=cart_id,
        slots=opt_slots,
        stores=store_configs,
        max_stores=max_stores,
        require_in_stock=require_in_stock,
    )
