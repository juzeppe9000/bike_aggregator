"""Extension ingest endpoints and pure SQLite cached-search endpoint."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.adapters.base import SearchResult
from app.api.carts import _build_cart_detail
from app.db import get_session, list_all_stores
from app.models import (
    Cart,
    CartDetailRead,
    CartSlot,
    SearchCache,
    SlotOffer,
    SlotOfferUpsert,
    Store,
    utcnow,
)
from app.services.search_service import (
    StoreSearchOutcome,
    UnifiedSearchResponse,
    _ensure_aware_utc,
    normalize_query,
)

router = APIRouter(prefix="/api", tags=["ingest"])


class IngestSearchRequest(BaseModel):
    store_id: str
    query: str = Field(min_length=1, max_length=200)
    results: list[SearchResult] = Field(default_factory=list)
    pt_confirmed: bool = True


class IngestSearchResponse(BaseModel):
    status: str
    store_id: str
    query_norm: str
    saved_count: int


class IngestProductRequest(BaseModel):
    store_id: str
    cart_id: int
    slot_id: int | None = None
    new_slot_label: str | None = None
    quantity: int = Field(default=1, ge=1)
    is_bulky: bool = False
    offer: SlotOfferUpsert


@router.post("/ingest/search", response_model=IngestSearchResponse)
def ingest_search_results(
    payload: IngestSearchRequest,
    session: Session = Depends(get_session),
) -> IngestSearchResponse:
    store = session.get(Store, payload.store_id)
    if store is None:
        raise HTTPException(status_code=404, detail=f"Store '{payload.store_id}' not found")

    q_norm = normalize_query(payload.query)
    if not q_norm:
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    now = utcnow()
    ttl = timedelta(hours=24)

    normalized_results = [
        r.model_copy(update={"store_id": payload.store_id}) for r in payload.results
    ]
    serialized = json.dumps([r.model_dump() for r in normalized_results], ensure_ascii=False)

    existing_cache = session.exec(
        select(SearchCache).where(
            SearchCache.store_id == payload.store_id,
            SearchCache.query_norm == q_norm,
        )
    ).first()
    if existing_cache is None:
        session.add(
            SearchCache(
                store_id=payload.store_id,
                query_norm=q_norm,
                results_json=serialized,
                fetched_at=now,
                expires_at=now + ttl,
            )
        )
    else:
        existing_cache.results_json = serialized
        existing_cache.fetched_at = now
        existing_cache.expires_at = now + ttl
        session.add(existing_cache)

    store.last_status = "ok"
    store.last_error = None
    if payload.pt_confirmed:
        store.pt_confirmed = True
        store.pt_confirmed_at = now
    session.add(store)
    session.commit()

    return IngestSearchResponse(
        status="ok",
        store_id=payload.store_id,
        query_norm=q_norm,
        saved_count=len(normalized_results),
    )


@router.get("/search/cached", response_model=UnifiedSearchResponse)
def get_cached_search(
    query: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=10, ge=1, le=40),
    session: Session = Depends(get_session),
) -> UnifiedSearchResponse:
    q_norm = normalize_query(query)
    now = utcnow()
    enabled_stores = [s for s in list_all_stores(session) if s.enabled]

    outcomes: list[StoreSearchOutcome] = []
    for store in enabled_stores:
        cache_row = session.exec(
            select(SearchCache).where(
                SearchCache.store_id == store.id,
                SearchCache.query_norm == q_norm,
            )
        ).first()
        if cache_row is not None and _ensure_aware_utc(cache_row.expires_at) > now:
            try:
                raw_items: list[dict[str, Any]] = json.loads(cache_row.results_json)
                results = [SearchResult.model_validate(item) for item in raw_items][:limit]
                outcomes.append(
                    StoreSearchOutcome(
                        store_id=store.id,
                        store_name=store.name,
                        status="ok",
                        cached=True,
                        fetched_at=cache_row.fetched_at,
                        results=results,
                    )
                )
                continue
            except Exception:
                pass

        fallback_status = store.last_status if store.last_status in ("bot_blocked", "error") else "skipped"
        outcomes.append(
            StoreSearchOutcome(
                store_id=store.id,
                store_name=store.name,
                status=fallback_status,
                cached=False,
                error=store.last_error if fallback_status in ("bot_blocked", "error") else None,
                results=[],
            )
        )

    return UnifiedSearchResponse(query=query, stores=outcomes)


@router.post("/ingest/product", response_model=CartDetailRead)
def ingest_product_to_cart(
    payload: IngestProductRequest,
    session: Session = Depends(get_session),
) -> CartDetailRead:
    store = session.get(Store, payload.store_id)
    if store is None:
        raise HTTPException(status_code=404, detail=f"Store '{payload.store_id}' not found")

    cart = session.get(Cart, payload.cart_id)
    if cart is None:
        raise HTTPException(status_code=404, detail=f"Cart {payload.cart_id} not found")

    now = utcnow()
    slot: CartSlot | None = None
    if payload.slot_id is not None:
        slot = session.get(CartSlot, payload.slot_id)
        if slot is None or slot.cart_id != payload.cart_id:
            raise HTTPException(
                status_code=404,
                detail=f"Slot {payload.slot_id} not found in cart {payload.cart_id}",
            )
    else:
        label = (payload.new_slot_label or payload.offer.product_title or "Imported Part").strip()[:200]
        slot = CartSlot(
            cart_id=payload.cart_id,
            label=label,
            mpn_or_query=payload.offer.mpn or label,
            quantity=payload.quantity,
            is_bulky=payload.is_bulky,
            sort_order=0,
        )
        session.add(slot)
        session.flush()

    assert slot.id is not None
    existing_offer = session.exec(
        select(SlotOffer).where(
            SlotOffer.slot_id == slot.id,
            SlotOffer.store_id == payload.store_id,
        )
    ).first()
    if existing_offer is None:
        existing_offer = SlotOffer(slot_id=slot.id, store_id=payload.store_id)

    off = payload.offer
    existing_offer.status = off.status
    existing_offer.product_url = off.product_url
    existing_offer.product_title = off.product_title
    existing_offer.variant_label = off.variant_label
    existing_offer.mpn = off.mpn
    existing_offer.unit_price_eur = off.unit_price_eur
    existing_offer.in_stock = off.in_stock
    existing_offer.stock_text = off.stock_text
    existing_offer.image_url = off.image_url
    existing_offer.vat_included_pt = off.vat_included_pt
    existing_offer.last_checked_at = now

    store.last_status = "ok"
    store.last_error = None
    store.pt_confirmed = True
    store.pt_confirmed_at = now
    cart.updated_at = now

    session.add(existing_offer)
    session.add(store)
    session.add(cart)
    session.commit()
    session.refresh(cart)
    return _build_cart_detail(session, cart)
