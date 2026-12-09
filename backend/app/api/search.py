"""Unified multi-store search and direct product URL inspection endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session

from app.adapters.base import ProductSnapshot, StoreBotBlockedError
from app.browser.manager import ManualSessionActiveError
from app.db import get_session
from app.models import ProductInspectRequest, SearchRequest
from app.services.price_service import inspect_product_url
from app.services.search_service import UnifiedSearchResponse, search_stores_concurrent

router = APIRouter(prefix="/api", tags=["search"])


@router.post("/search", response_model=UnifiedSearchResponse)
async def unified_search(
    payload: SearchRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> UnifiedSearchResponse:
    return await search_stores_concurrent(
        session=session,
        registry=request.app.state.registry,
        query=payload.query,
        store_ids=payload.store_ids,
        limit=payload.limit,
        force_refresh=payload.force_refresh,
    )


@router.post("/products/inspect", response_model=ProductSnapshot)
async def inspect_product(
    payload: ProductInspectRequest,
    request: Request,
) -> ProductSnapshot:
    try:
        return await inspect_product_url(
            registry=request.app.state.registry,
            url=payload.url,
            store_id=payload.store_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except StoreBotBlockedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ManualSessionActiveError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to inspect URL: {exc}") from exc
