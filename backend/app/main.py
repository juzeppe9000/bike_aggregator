"""FastAPI application factory and lifespan management."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session

from app.adapters.registry import AdapterRegistry
from app.api.carts import router as carts_router
from app.api.ingest import router as ingest_router
from app.api.search import router as search_router
from app.api.stores import router as stores_router
from app.browser.manager import BrowserSessionManager
from app.config import load_yaml_config
from app.db import get_engine, init_db, list_all_stores, resolve_store_browser_config


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yaml_cfg = load_yaml_config()
    with Session(get_engine()) as session:
        store_configs = {
            s.id: resolve_store_browser_config(s, yaml_cfg)
            for s in list_all_stores(session)
        }
    browser_manager = BrowserSessionManager(store_configs=store_configs)
    registry = AdapterRegistry(browser_manager=browser_manager, yaml_config=yaml_cfg)
    app.state.browser_manager = browser_manager
    app.state.registry = registry
    try:
        yield
    finally:
        await browser_manager.close_all()


def create_app() -> FastAPI:
    app = FastAPI(
        title="EU Bike Parts Price Comparator & Cart Optimizer (Portugal Edition)",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_origin_regex=r"^chrome-extension://.*$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(stores_router)
    app.include_router(search_router)
    app.include_router(carts_router)
    app.include_router(ingest_router)
    return app


app = create_app()
