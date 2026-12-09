"""Product URL inspection and live cart price refresh service."""

from __future__ import annotations

import asyncio
from datetime import datetime

from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.adapters.base import ProductSnapshot, StoreBotBlockedError
from app.adapters.registry import AdapterRegistry
from app.models import CartSlot, PriceSnapshot, SlotOffer, Store, utcnow


class OfferRefreshResult(BaseModel):
    slot_id: int
    offer_id: int
    store_id: str
    status: str  # updated | bot_blocked | error | skipped
    price_eur: float | None = None
    in_stock: bool | None = None
    error: str | None = None
    checked_at: datetime | None = None


class CartRefreshResponse(BaseModel):
    cart_id: int
    updated_count: int = 0
    blocked_count: int = 0
    error_count: int = 0
    results: list[OfferRefreshResult] = Field(default_factory=list)


async def inspect_product_url(
    registry: AdapterRegistry,
    url: str,
    store_id: str | None = None,
) -> ProductSnapshot:
    """Resolve the matching store adapter for a URL and fetch live ProductSnapshot."""
    resolved_id = store_id or registry.detect_store_id_for_url(url)
    if not resolved_id:
        raise ValueError(f"Could not match URL to any configured store: {url}")
    adapter = registry.get(resolved_id)
    if adapter is None:
        raise ValueError(f"No adapter registered for store '{resolved_id}'")
    return await adapter.get_product_details(url)


async def refresh_cart_prices(
    session: Session,
    registry: AdapterRegistry,
    cart_id: int,
) -> CartRefreshResponse:
    """Refresh live prices for all pinned offers in a cart that have a product_url."""
    slots = list(session.exec(select(CartSlot).where(CartSlot.cart_id == cart_id)).all())
    slot_ids = [s.id for s in slots if s.id is not None]
    if not slot_ids:
        return CartRefreshResponse(cart_id=cart_id)

    offers = list(
        session.exec(
            select(SlotOffer).where(
                SlotOffer.slot_id.in_(slot_ids),  # type: ignore[attr-defined]
                SlotOffer.status == "pinned",
            )
        ).all()
    )

    by_store: dict[str, list[SlotOffer]] = {}
    results: list[OfferRefreshResult] = []
    for offer in offers:
        if not offer.product_url:
            results.append(
                OfferRefreshResult(
                    slot_id=offer.slot_id,
                    offer_id=offer.id or 0,
                    store_id=offer.store_id,
                    status="skipped",
                    price_eur=offer.unit_price_eur,
                    in_stock=offer.in_stock,
                    error="No product URL pinned (manual price only).",
                )
            )
            continue
        by_store.setdefault(offer.store_id, []).append(offer)

    async def _refresh_store_group(store_id: str, store_offers: list[SlotOffer]) -> list[tuple[SlotOffer, ProductSnapshot | Exception]]:
        adapter = registry.get(store_id)
        if adapter is None:
            return [(o, RuntimeError(f"No adapter for '{store_id}'")) for o in store_offers]
        out: list[tuple[SlotOffer, ProductSnapshot | Exception]] = []
        for offer in store_offers:
            try:
                snap = await adapter.get_product_details(offer.product_url or "")
                out.append((offer, snap))
            except Exception as exc:
                out.append((offer, exc))
        return out

    grouped_outcomes = await asyncio.gather(
        *(_refresh_store_group(sid, offs) for sid, offs in by_store.items())
    )

    updated_count = 0
    blocked_count = 0
    error_count = 0
    now = utcnow()

    for group in grouped_outcomes:
        for offer, snap_or_exc in group:
            store_row = session.get(Store, offer.store_id)
            if isinstance(snap_or_exc, StoreBotBlockedError):
                blocked_count += 1
                if store_row is not None:
                    store_row.last_status = "bot_blocked"
                    store_row.last_error = str(snap_or_exc)
                    session.add(store_row)
                results.append(
                    OfferRefreshResult(
                        slot_id=offer.slot_id,
                        offer_id=offer.id or 0,
                        store_id=offer.store_id,
                        status="bot_blocked",
                        price_eur=offer.unit_price_eur,
                        in_stock=offer.in_stock,
                        error=str(snap_or_exc),
                    )
                )
            elif isinstance(snap_or_exc, Exception):
                error_count += 1
                if store_row is not None:
                    store_row.last_status = "error"
                    store_row.last_error = str(snap_or_exc)
                    session.add(store_row)
                results.append(
                    OfferRefreshResult(
                        slot_id=offer.slot_id,
                        offer_id=offer.id or 0,
                        store_id=offer.store_id,
                        status="error",
                        price_eur=offer.unit_price_eur,
                        in_stock=offer.in_stock,
                        error=str(snap_or_exc),
                    )
                )
            else:
                updated_count += 1
                snap = snap_or_exc
                if snap.price_eur is not None:
                    offer.unit_price_eur = snap.price_eur
                if snap.in_stock is not None:
                    offer.in_stock = snap.in_stock
                if snap.stock_text is not None:
                    offer.stock_text = snap.stock_text
                if snap.title:
                    offer.product_title = snap.title
                if snap.image_url and not offer.image_url:
                    offer.image_url = snap.image_url
                if snap.mpn and not offer.mpn:
                    offer.mpn = snap.mpn
                if snap.variant_label and not offer.variant_label:
                    offer.variant_label = snap.variant_label
                offer.vat_included_pt = snap.vat_included_pt
                offer.last_checked_at = now
                session.add(offer)

                session.add(
                    PriceSnapshot(
                        store_id=offer.store_id,
                        product_url=offer.product_url or snap.product_url,
                        variant_label=offer.variant_label,
                        price_eur=snap.price_eur,
                        in_stock=snap.in_stock,
                        stock_text=snap.stock_text,
                        raw_vat_text=snap.raw_vat_text,
                        captured_at=now,
                    )
                )
                if store_row is not None:
                    store_row.last_status = "ok"
                    store_row.last_error = None
                    store_row.pt_confirmed = True
                    store_row.pt_confirmed_at = now
                    session.add(store_row)

                results.append(
                    OfferRefreshResult(
                        slot_id=offer.slot_id,
                        offer_id=offer.id or 0,
                        store_id=offer.store_id,
                        status="updated",
                        price_eur=offer.unit_price_eur,
                        in_stock=offer.in_stock,
                        checked_at=now,
                    )
                )

    session.commit()
    return CartRefreshResponse(
        cart_id=cart_id,
        updated_count=updated_count,
        blocked_count=blocked_count,
        error_count=error_count,
        results=results,
    )
