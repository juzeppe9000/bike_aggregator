"""Concurrent multi-store search service with SQLite TTL caching."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.adapters.base import BaseStoreAdapter, SearchResult, StoreBotBlockedError
from app.adapters.registry import AdapterRegistry
from app.browser.manager import ManualSessionActiveError
from app.config import load_yaml_config
from app.models import SearchCache, Store, utcnow


class StoreSearchOutcome(BaseModel):
    store_id: str
    store_name: str
    status: str  # ok | bot_blocked | error | skipped
    cached: bool = False
    fetched_at: datetime | None = None
    error: str | None = None
    results: list[SearchResult] = Field(default_factory=list)


class UnifiedSearchResponse(BaseModel):
    query: str
    stores: list[StoreSearchOutcome] = Field(default_factory=list)


def normalize_query(query: str) -> str:
    return " ".join(query.strip().lower().split())


def _ensure_aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def search_stores_concurrent(
    session: Session,
    registry: AdapterRegistry,
    query: str,
    store_ids: list[str] | None = None,
    limit: int = 5,
    force_refresh: bool = False,
) -> UnifiedSearchResponse:
    """Search all enabled (or requested) stores concurrently, using SQLite TTL cache."""
    cfg = load_yaml_config()
    ttl = timedelta(minutes=cfg.settings.search_cache_ttl_minutes)
    q_norm = normalize_query(query)
    now = utcnow()

    stmt = select(Store).where(Store.enabled == True).order_by(Store.id)  # noqa: E712
    db_stores = list(session.exec(stmt).all())
    if store_ids:
        wanted = set(store_ids)
        db_stores = [s for s in db_stores if s.id in wanted]

    outcomes_by_id: dict[str, StoreSearchOutcome] = {}
    to_fetch: list[tuple[Store, BaseStoreAdapter]] = []

    for store_row in db_stores:
        adapter = registry.get(store_row.id)
        if adapter is None:
            outcomes_by_id[store_row.id] = StoreSearchOutcome(
                store_id=store_row.id,
                store_name=store_row.name,
                status="error",
                error=f"No adapter registered for '{store_row.id}'",
            )
            continue

        if not force_refresh:
            cache_row = session.exec(
                select(SearchCache).where(
                    SearchCache.store_id == store_row.id,
                    SearchCache.query_norm == q_norm,
                )
            ).first()
            if cache_row is not None and _ensure_aware_utc(cache_row.expires_at) > now:
                try:
                    raw_items: list[dict[str, Any]] = json.loads(cache_row.results_json)
                    cached_results = [SearchResult.model_validate(item) for item in raw_items][:limit]
                    outcomes_by_id[store_row.id] = StoreSearchOutcome(
                        store_id=store_row.id,
                        store_name=store_row.name,
                        status="ok",
                        cached=True,
                        fetched_at=cache_row.fetched_at,
                        results=cached_results,
                    )
                    continue
                except Exception:
                    pass

        to_fetch.append((store_row, adapter))

    async def _run_one(store_row: Store, adapter: BaseStoreAdapter) -> tuple[str, list[SearchResult] | Exception]:
        try:
            res = await adapter.search(query, limit=limit)
            return store_row.id, res
        except Exception as exc:
            return store_row.id, exc

    if to_fetch:
        fetch_results = await asyncio.gather(*(_run_one(sr, ad) for sr, ad in to_fetch))
        fetch_time = utcnow()
        store_map = {sr.id: sr for sr, _ in to_fetch}

        for sid, res_or_exc in fetch_results:
            store_row = store_map[sid]
            if isinstance(res_or_exc, StoreBotBlockedError):
                store_row.last_status = "bot_blocked"
                store_row.last_error = str(res_or_exc)
                session.add(store_row)
                outcomes_by_id[sid] = StoreSearchOutcome(
                    store_id=sid,
                    store_name=store_row.name,
                    status="bot_blocked",
                    error=str(res_or_exc),
                )
            elif isinstance(res_or_exc, ManualSessionActiveError):
                outcomes_by_id[sid] = StoreSearchOutcome(
                    store_id=sid,
                    store_name=store_row.name,
                    status="error",
                    error=str(res_or_exc),
                )
            elif isinstance(res_or_exc, Exception):
                store_row.last_status = "error"
                store_row.last_error = str(res_or_exc)
                session.add(store_row)
                outcomes_by_id[sid] = StoreSearchOutcome(
                    store_id=sid,
                    store_name=store_row.name,
                    status="error",
                    error=str(res_or_exc),
                )
            else:
                store_row.last_status = "ok"
                store_row.last_error = None
                store_row.pt_confirmed = True
                store_row.pt_confirmed_at = fetch_time
                session.add(store_row)

                if res_or_exc:
                    existing_cache = session.exec(
                        select(SearchCache).where(
                            SearchCache.store_id == sid,
                            SearchCache.query_norm == q_norm,
                        )
                    ).first()
                    serialized = json.dumps([r.model_dump() for r in res_or_exc], ensure_ascii=False)
                    if existing_cache is None:
                        session.add(
                            SearchCache(
                                store_id=sid,
                                query_norm=q_norm,
                                results_json=serialized,
                                fetched_at=fetch_time,
                                expires_at=fetch_time + ttl,
                            )
                        )
                    else:
                        existing_cache.results_json = serialized
                        existing_cache.fetched_at = fetch_time
                        existing_cache.expires_at = fetch_time + ttl
                        session.add(existing_cache)

                outcomes_by_id[sid] = StoreSearchOutcome(
                    store_id=sid,
                    store_name=store_row.name,
                    status="ok",
                    cached=False,
                    fetched_at=fetch_time,
                    results=res_or_exc[:limit],
                )
        session.commit()

    ordered = [outcomes_by_id[sr.id] for sr in db_stores if sr.id in outcomes_by_id]
    return UnifiedSearchResponse(query=query, stores=ordered)
