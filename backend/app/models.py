"""SQLModel database tables and Pydantic API schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import UniqueConstraint
from sqlmodel import Column, ForeignKey, Integer, SQLModel
from sqlmodel import Field as SQLField


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Database Tables (SQLModel)
# ---------------------------------------------------------------------------


class Store(SQLModel, table=True):
    __tablename__ = "stores"

    id: str = SQLField(primary_key=True, max_length=64)
    name: str
    base_url: str
    enabled: bool = SQLField(default=True)
    pt_confirmed: bool = SQLField(default=False)
    pt_confirmed_at: datetime | None = SQLField(default=None)
    last_status: str = SQLField(default="unknown", max_length=32)
    last_error: str | None = SQLField(default=None)
    shipping_rules_json: str = SQLField(default="{}")
    browser_config_json: str = SQLField(default="{}")


class SearchCache(SQLModel, table=True):
    __tablename__ = "search_cache"
    __table_args__ = (UniqueConstraint("store_id", "query_norm", name="uq_search_cache_store_query"),)

    id: int | None = SQLField(default=None, primary_key=True)
    store_id: str = SQLField(
        sa_column=Column(ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False)
    )
    query_norm: str = SQLField(index=True, max_length=256)
    results_json: str = SQLField(default="[]")
    fetched_at: datetime = SQLField(default_factory=utcnow)
    expires_at: datetime = SQLField(default_factory=utcnow)


class Cart(SQLModel, table=True):
    __tablename__ = "carts"

    id: int | None = SQLField(default=None, primary_key=True)
    name: str = SQLField(max_length=200)
    description: str | None = SQLField(default=None)
    created_at: datetime = SQLField(default_factory=utcnow)
    updated_at: datetime = SQLField(default_factory=utcnow)


class CartSlot(SQLModel, table=True):
    __tablename__ = "cart_slots"

    id: int | None = SQLField(default=None, primary_key=True)
    cart_id: int = SQLField(
        sa_column=Column(Integer, ForeignKey("carts.id", ondelete="CASCADE"), index=True, nullable=False)
    )
    label: str = SQLField(max_length=200)
    mpn_or_query: str | None = SQLField(default=None, max_length=200)
    quantity: int = SQLField(default=1, ge=1)
    is_bulky: bool = SQLField(default=False)
    sort_order: int = SQLField(default=0)


class SlotOffer(SQLModel, table=True):
    __tablename__ = "slot_offers"
    __table_args__ = (UniqueConstraint("slot_id", "store_id", name="uq_slot_offer_slot_store"),)

    id: int | None = SQLField(default=None, primary_key=True)
    slot_id: int = SQLField(
        sa_column=Column(Integer, ForeignKey("cart_slots.id", ondelete="CASCADE"), index=True, nullable=False)
    )
    store_id: str = SQLField(
        sa_column=Column(ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False)
    )
    status: str = SQLField(default="pinned", max_length=32)  # pinned | unavailable | skipped
    product_url: str | None = SQLField(default=None)
    product_title: str | None = SQLField(default=None)
    variant_label: str | None = SQLField(default=None)
    mpn: str | None = SQLField(default=None)
    unit_price_eur: float | None = SQLField(default=None)
    in_stock: bool | None = SQLField(default=None)
    stock_text: str | None = SQLField(default=None)
    image_url: str | None = SQLField(default=None)
    vat_included_pt: bool = SQLField(default=True)
    last_checked_at: datetime | None = SQLField(default=None)


class PriceSnapshot(SQLModel, table=True):
    __tablename__ = "price_snapshots"

    id: int | None = SQLField(default=None, primary_key=True)
    store_id: str = SQLField(
        sa_column=Column(ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False)
    )
    product_url: str = SQLField(index=True)
    variant_label: str | None = SQLField(default=None)
    price_eur: float | None = SQLField(default=None)
    in_stock: bool | None = SQLField(default=None)
    stock_text: str | None = SQLField(default=None)
    raw_vat_text: str | None = SQLField(default=None)
    captured_at: datetime = SQLField(default_factory=utcnow)


class CartShippingOverride(SQLModel, table=True):
    __tablename__ = "cart_shipping_overrides"
    __table_args__ = (UniqueConstraint("cart_id", "store_id", name="uq_cart_shipping_override"),)

    id: int | None = SQLField(default=None, primary_key=True)
    cart_id: int = SQLField(
        sa_column=Column(Integer, ForeignKey("carts.id", ondelete="CASCADE"), index=True, nullable=False)
    )
    store_id: str = SQLField(
        sa_column=Column(ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False)
    )
    override_shipping_eur: float | None = SQLField(default=None)
    note: str | None = SQLField(default=None)


# ---------------------------------------------------------------------------
# API Request / Response Schemas
# ---------------------------------------------------------------------------


class StoreRead(BaseModel):
    id: str
    name: str
    base_url: str
    enabled: bool
    pt_confirmed: bool
    pt_confirmed_at: datetime | None
    last_status: str
    last_error: str | None
    shipping_rules: dict[str, Any]
    browser_config: dict[str, Any]
    manual_session_active: bool = False


class StorePatch(BaseModel):
    enabled: bool | None = None
    shipping_rules: dict[str, Any] | None = None
    browser_config: dict[str, Any] | None = None


class ManualSetupStartResponse(BaseModel):
    store_id: str
    status: str
    message: str
    url: str


class ManualSetupFinishRequest(BaseModel):
    pt_confirmed: bool = True


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    store_ids: list[str] | None = None
    limit: int = Field(default=5, ge=1, le=20)
    force_refresh: bool = False


class ProductInspectRequest(BaseModel):
    url: str = Field(min_length=8)
    store_id: str | None = None


class CartCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None


class CartPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None


class CartSlotCreate(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    mpn_or_query: str | None = None
    quantity: int = Field(default=1, ge=1)
    is_bulky: bool = False
    sort_order: int = 0


class CartSlotPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=200)
    mpn_or_query: str | None = None
    quantity: int | None = Field(default=None, ge=1)
    is_bulky: bool | None = None
    sort_order: int | None = None


class SlotOfferUpsert(BaseModel):
    status: Literal["pinned", "unavailable", "skipped"] = "pinned"
    product_url: str | None = None
    product_title: str | None = None
    variant_label: str | None = None
    mpn: str | None = None
    unit_price_eur: float | None = Field(default=None, ge=0.0)
    in_stock: bool | None = None
    stock_text: str | None = None
    image_url: str | None = None
    vat_included_pt: bool = True


class ShippingOverrideUpsert(BaseModel):
    override_shipping_eur: float | None = Field(default=None, ge=0.0)
    note: str | None = None


class SlotOfferRead(BaseModel):
    id: int
    slot_id: int
    store_id: str
    status: str
    product_url: str | None
    product_title: str | None
    variant_label: str | None
    mpn: str | None
    unit_price_eur: float | None
    in_stock: bool | None
    stock_text: str | None
    image_url: str | None
    vat_included_pt: bool
    last_checked_at: datetime | None


class CartSlotRead(BaseModel):
    id: int
    cart_id: int
    label: str
    mpn_or_query: str | None
    quantity: int
    is_bulky: bool
    sort_order: int
    offers: list[SlotOfferRead] = Field(default_factory=list)


class ShippingOverrideRead(BaseModel):
    id: int
    cart_id: int
    store_id: str
    override_shipping_eur: float | None
    note: str | None


class CartSummaryRead(BaseModel):
    id: int
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    slot_count: int = 0


class CartDetailRead(BaseModel):
    id: int
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    slots: list[CartSlotRead] = Field(default_factory=list)
    shipping_overrides: list[ShippingOverrideRead] = Field(default_factory=list)
