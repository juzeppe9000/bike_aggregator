"""Store status, shipping rules, and Manual Session Setup endpoints."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlmodel import Session

from app.browser.manager import BrowserSessionManager
from app.config import BrowserConfig, ShippingRuleConfig, load_yaml_config
from app.db import get_session, list_all_stores, resolve_store_browser_config
from app.models import (
    ManualSetupFinishRequest,
    ManualSetupStartResponse,
    Store,
    StorePatch,
    StoreRead,
    utcnow,
)

router = APIRouter(prefix="/api/stores", tags=["stores"])


def _to_store_read(store: Store, browser_manager: BrowserSessionManager) -> StoreRead:
    try:
        rules = json.loads(store.shipping_rules_json or "{}")
    except Exception:
        rules = {}
    return StoreRead(
        id=store.id,
        name=store.name,
        base_url=store.base_url,
        enabled=store.enabled,
        pt_confirmed=store.pt_confirmed,
        pt_confirmed_at=store.pt_confirmed_at,
        last_status=store.last_status,
        last_error=store.last_error,
        shipping_rules=rules,
        browser_config=browser_manager.get_store_config(store.id).model_dump(),
        manual_session_active=browser_manager.is_manual_session_active(store.id),
    )


@router.get("", response_model=list[StoreRead])
def list_stores(request: Request, session: Session = Depends(get_session)) -> list[StoreRead]:
    browser_manager: BrowserSessionManager = request.app.state.browser_manager
    return [_to_store_read(s, browser_manager) for s in list_all_stores(session)]


@router.patch("/{store_id}", response_model=StoreRead)
def update_store(
    store_id: str,
    payload: StorePatch,
    request: Request,
    session: Session = Depends(get_session),
) -> StoreRead:
    store = session.get(Store, store_id)
    if store is None:
        raise HTTPException(status_code=404, detail=f"Store '{store_id}' not found")

    if payload.enabled is not None:
        store.enabled = payload.enabled

    if payload.shipping_rules is not None:
        validated = ShippingRuleConfig.model_validate(payload.shipping_rules)
        store.shipping_rules_json = json.dumps(validated.model_dump())
        adapter = request.app.state.registry.get(store_id)
        if adapter is not None:
            adapter.shipping_rule = validated

    if payload.browser_config is not None:
        browser_manager: BrowserSessionManager = request.app.state.browser_manager
        if payload.browser_config == {}:
            store.browser_config_json = "{}"
            effective = resolve_store_browser_config(store, load_yaml_config())
            browser_manager.set_store_config(store_id, effective)
        else:
            try:
                validated_browser = BrowserConfig.model_validate(payload.browser_config)
            except ValidationError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            store.browser_config_json = json.dumps(validated_browser.model_dump())
            browser_manager.set_store_config(store_id, validated_browser)

    session.add(store)
    session.commit()
    session.refresh(store)
    return _to_store_read(store, request.app.state.browser_manager)


@router.post("/{store_id}/manual-setup/start", response_model=ManualSetupStartResponse)
async def start_manual_setup(
    store_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> ManualSetupStartResponse:
    store = session.get(Store, store_id)
    if store is None:
        raise HTTPException(status_code=404, detail=f"Store '{store_id}' not found")

    browser_manager: BrowserSessionManager = request.app.state.browser_manager
    opened_url = await browser_manager.start_manual_session(store_id, store.base_url)
    return ManualSetupStartResponse(
        store_id=store_id,
        status="open",
        message=(
            f"Visible browser opened for {store.name}. Confirm Portugal shipping (EUR, 23% PT VAT) "
            "or pass any verification in the window, then call Finish Setup."
        ),
        url=opened_url,
    )


@router.post("/{store_id}/manual-setup/finish", response_model=StoreRead)
async def finish_manual_setup(
    store_id: str,
    request: Request,
    payload: ManualSetupFinishRequest | None = None,
    session: Session = Depends(get_session),
) -> StoreRead:
    store = session.get(Store, store_id)
    if store is None:
        raise HTTPException(status_code=404, detail=f"Store '{store_id}' not found")

    browser_manager: BrowserSessionManager = request.app.state.browser_manager
    await browser_manager.finish_manual_session(store_id)

    pt_confirmed = payload.pt_confirmed if payload is not None else True
    store.pt_confirmed = pt_confirmed
    if pt_confirmed:
        store.pt_confirmed_at = utcnow()
        store.last_status = "ok"
        store.last_error = None
    session.add(store)
    session.commit()
    session.refresh(store)
    return _to_store_read(store, browser_manager)
