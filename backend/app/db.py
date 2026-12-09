"""Database engine setup, initialization, and session dependency."""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path

from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine, select

from app.config import AppYamlConfig, BrowserConfig, get_db_path, load_yaml_config
from app.models import Store


def create_sqlite_engine(db_path: Path | str | None = None) -> Engine:
    path = Path(db_path) if db_path else get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_sqlite_engine()
    return _engine


def reset_engine(db_path: Path | str | None = None) -> Engine:
    """Rebind the global engine (primarily for tests)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = create_sqlite_engine(db_path)
    return _engine


def sync_stores_from_yaml(session: Session) -> None:
    """Seed or update store metadata from config/stores.yaml without losing PT confirmation."""
    cfg = load_yaml_config()
    for store_id, store_cfg in cfg.stores.items():
        existing = session.get(Store, store_id)
        rules_json = json.dumps(store_cfg.shipping_pt.model_dump())
        if existing is None:
            session.add(
                Store(
                    id=store_id,
                    name=store_cfg.name,
                    base_url=store_cfg.base_url,
                    enabled=store_cfg.enabled,
                    pt_confirmed=False,
                    last_status="unknown",
                    shipping_rules_json=rules_json,
                )
            )
        else:
            existing.name = store_cfg.name
            existing.base_url = store_cfg.base_url
            if not existing.shipping_rules_json or existing.shipping_rules_json == "{}":
                existing.shipping_rules_json = rules_json
            session.add(existing)
    session.commit()


def _ensure_schema_migrations(engine: Engine) -> None:
    """Apply lightweight additive SQLite migrations for existing local databases."""
    with engine.begin() as conn:
        cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(stores)")).fetchall()
        }
        if "browser_config_json" not in cols:
            conn.execute(
                text("ALTER TABLE stores ADD COLUMN browser_config_json TEXT NOT NULL DEFAULT '{}'")
            )


def resolve_store_browser_config(
    store: Store,
    yaml_cfg: AppYamlConfig | None = None,
) -> BrowserConfig:
    """Return effective BrowserConfig: DB override if non-empty, else YAML default."""
    raw_json = (store.browser_config_json or "").strip()
    if raw_json and raw_json != "{}":
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict) and parsed:
                return BrowserConfig.model_validate(parsed)
        except Exception:
            pass
    cfg = yaml_cfg or load_yaml_config()
    store_cfg = cfg.stores.get(store.id)
    if store_cfg is not None:
        return store_cfg.browser
    return BrowserConfig()


def init_db(engine: Engine | None = None) -> None:
    target_engine = engine or get_engine()
    SQLModel.metadata.create_all(target_engine)
    _ensure_schema_migrations(target_engine)
    with Session(target_engine) as session:
        sync_stores_from_yaml(session)


def get_session() -> Generator[Session, None, None]:
    with Session(get_engine()) as session:
        yield session


def list_all_stores(session: Session) -> list[Store]:
    return list(session.exec(select(Store).order_by(Store.id)).all())
