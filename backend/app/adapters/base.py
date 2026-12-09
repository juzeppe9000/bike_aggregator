"""BaseStoreAdapter contract, shared DTOs, shipping helper, and passive bot detection."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

from playwright.async_api import Page
from pydantic import BaseModel, Field

from app.browser.manager import BrowserSessionManager
from app.config import ShippingRuleConfig


class StoreAdapterError(Exception):
    """Base error raised by store adapters."""


class StoreBotBlockedError(StoreAdapterError):
    """Raised when a store responds with an access block or bot verification gate."""

    def __init__(
        self,
        store_id: str,
        status_code: int | None = None,
        vendor: str = "unknown",
        detail: str = "",
    ) -> None:
        self.store_id = store_id
        self.status_code = status_code
        self.vendor = vendor
        self.detail = detail
        msg = (
            f"Store '{store_id}' blocked automated access ({vendor}, HTTP {status_code}). "
            "Use Manual Session Setup or enter product details manually."
        )
        if detail:
            msg = f"{msg} [{detail}]"
        super().__init__(msg)


class SearchResult(BaseModel):
    store_id: str
    title: str
    price_eur: float | None = None
    in_stock: bool | None = None
    stock_text: str | None = None
    product_url: str
    image_url: str | None = None
    variant_label: str | None = None
    mpn: str | None = None
    vat_included_pt: bool = True


class ProductVariant(BaseModel):
    label: str
    price_eur: float | None = None
    in_stock: bool | None = None
    stock_text: str | None = None
    url: str | None = None
    mpn: str | None = None


class ProductSnapshot(BaseModel):
    store_id: str
    product_url: str
    title: str
    price_eur: float | None = None
    in_stock: bool | None = None
    stock_text: str | None = None
    image_url: str | None = None
    mpn: str | None = None
    variant_label: str | None = None
    variants: list[ProductVariant] = Field(default_factory=list)
    vat_included_pt: bool = True
    raw_vat_text: str | None = None
    captured_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CartItemForShipping(BaseModel):
    slot_id: int | None = None
    quantity: int = Field(default=1, ge=1)
    unit_price_eur: float = Field(default=0.0, ge=0.0)
    is_bulky: bool = False


class ShippingEstimate(BaseModel):
    store_id: str
    cost_eur: float
    min_cost_eur: float | None = None
    max_cost_eur: float | None = None
    is_estimated_range: bool = False
    is_bulky_applied: bool = False
    rule_model: str = "flat_rate"
    notes: str = ""


def calculate_shipping_from_rule(
    store_id: str,
    rule: ShippingRuleConfig,
    items: list[CartItemForShipping],
) -> ShippingEstimate:
    """Compute Portugal shipping cost from a configurable ShippingRuleConfig."""
    if not items:
        return ShippingEstimate(
            store_id=store_id,
            cost_eur=0.0,
            min_cost_eur=0.0,
            max_cost_eur=0.0,
            is_estimated_range=False,
            is_bulky_applied=False,
            rule_model=rule.model,
            notes="No items assigned to store.",
        )

    subtotal = sum(item.unit_price_eur * item.quantity for item in items)
    has_bulky = any(item.is_bulky for item in items)
    bulky_extra = rule.bulky_surcharge_eur if has_bulky else 0.0

    if rule.model == "tiered_threshold":
        threshold = rule.threshold_eur or 0.0
        above_rate = (
            rule.above_threshold_rate_eur
            if rule.above_threshold_rate_eur is not None
            else rule.base_rate_eur
        )
        base = above_rate if subtotal >= threshold else rule.base_rate_eur
        cost = round(base + bulky_extra, 2)
        return ShippingEstimate(
            store_id=store_id,
            cost_eur=cost,
            is_estimated_range=False,
            is_bulky_applied=has_bulky and bulky_extra > 0,
            rule_model=rule.model,
            notes=rule.notes,
        )

    if rule.model == "weight_range":
        min_cost = round(rule.base_rate_eur + bulky_extra, 2)
        max_base = rule.max_rate_eur if rule.max_rate_eur is not None else rule.base_rate_eur
        max_cost = round(max_base + bulky_extra, 2)
        return ShippingEstimate(
            store_id=store_id,
            cost_eur=min_cost,
            min_cost_eur=min_cost,
            max_cost_eur=max_cost,
            is_estimated_range=max_cost > min_cost,
            is_bulky_applied=has_bulky and bulky_extra > 0,
            rule_model=rule.model,
            notes=rule.notes,
        )

    # Default: flat_rate
    cost = round(rule.base_rate_eur + bulky_extra, 2)
    return ShippingEstimate(
        store_id=store_id,
        cost_eur=cost,
        is_estimated_range=False,
        is_bulky_applied=has_bulky and bulky_extra > 0,
        rule_model=rule.model,
        notes=rule.notes,
    )


_PRICE_RE = re.compile(r"(?:€\s*)?(\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2}))(?:\s*€)?")


def parse_eur_price(text: str | int | float | None) -> float | None:
    """Parse European or US formatted EUR price strings into a float."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        val = float(text)
        return round(val, 2) if val >= 0 else None
    cleaned = str(text).strip()
    if not cleaned:
        return None
    match = _PRICE_RE.search(cleaned)
    if not match:
        return None
    num = match.group(1)
    if "," in num and "." in num:
        # Assume whichever comes last is decimal separator
        if num.rfind(",") > num.rfind("."):
            num = num.replace(".", "").replace(",", ".")
        else:
            num = num.replace(",", "")
    elif "," in num:
        num = num.replace(",", ".")
    try:
        return round(float(num), 2)
    except ValueError:
        return None


_BOT_TITLES = (
    "just a moment",
    "attention required",
    "access denied",
    "verify you are human",
    "security check",
    "human verification",
    "pardon our interruption",
)


async def detect_bot_block(page: Page, store_id: str, status: int | None = None) -> None:
    """Passively detect bot/WAF challenge pages and raise StoreBotBlockedError without interacting."""
    title = ""
    html = ""
    try:
        title = await page.title()
    except Exception:
        pass
    try:
        html = await page.content()
    except Exception:
        pass

    title_low = title.lower()
    html_low = html.lower()

    vendor = ""
    if "attention required" in title_low or "cf-error-details" in html_low or "challenge-platform" in html_low or "cf-turnstile" in html_low:
        vendor = "Cloudflare"
    elif "access denied" in title_low and ("akamai" in html_low or "edgesuite" in html_low or status == 403):
        vendor = "Akamai"
    elif "datadome" in html_low:
        vendor = "DataDome"
    elif "px-captcha" in html_low:
        vendor = "PerimeterX"
    elif any(t in title_low for t in _BOT_TITLES):
        vendor = "BotGate"
    elif status in (403, 429, 503):
        vendor = f"HTTP {status}"

    if not vendor:
        try:
            iframe_srcs = await page.evaluate(
                """() => Array.from(document.querySelectorAll('iframe'))
                    .map(f => f.src || '').filter(Boolean).slice(0, 12)"""
            )
            for src in iframe_srcs:
                low = src.lower()
                if "recaptcha/enterprise/anchor" in low:
                    continue  # Passive storefront reCAPTCHA Enterprise anchor is not a blocking gate
                if any(k in low for k in ("turnstile", "datadome", "captcha", "challenge")):
                    vendor = "ChallengeIframe"
                    break
        except Exception:
            pass

    if vendor:
        raise StoreBotBlockedError(
            store_id=store_id,
            status_code=status,
            vendor=vendor,
            detail=title[:80],
        )


def _find_product_node(obj: Any) -> dict[str, Any] | None:
    if isinstance(obj, list):
        for elem in obj:
            found = _find_product_node(elem)
            if found:
                return found
        return None
    if not isinstance(obj, dict):
        return None
    typ = obj.get("@type")
    types = typ if isinstance(typ, list) else [typ]
    if any(t in ("Product", "ProductGroup") for t in types):
        return obj
    if "mainEntity" in obj:
        found = _find_product_node(obj["mainEntity"])
        if found:
            return found
    if "@graph" in obj:
        found = _find_product_node(obj["@graph"])
        if found:
            return found
    return None


async def extract_json_ld_product(page: Page) -> dict[str, Any] | None:
    """Extract the first schema.org Product or ProductGroup JSON-LD object on the current page."""
    try:
        blocks = await page.evaluate(
            """() => Array.from(document.querySelectorAll('script[type="application/ld+json"]'))
                .map(s => s.textContent || '')"""
        )
    except Exception:
        return None

    for raw in blocks:
        try:
            parsed = json.loads(raw)
        except Exception:
            continue
        found = _find_product_node(parsed)
        if found is not None:
            return found
    return None


def _parse_availability(avail: Any) -> tuple[bool | None, str | None]:
    if not avail:
        return None, None
    s = str(avail)
    low = s.lower()
    if "instock" in low or "limitedavailability" in low or "onlineonly" in low:
        return True, "In stock"
    if "outofstock" in low or "soldout" in low or "discontinued" in low:
        return False, "Out of stock"
    if "preorder" in low or "backorder" in low:
        return False, "Backorder / Preorder"
    return None, s.rsplit("/", 1)[-1]


def _extract_image_url(img_field: Any) -> str | None:
    if isinstance(img_field, str):
        return img_field
    if isinstance(img_field, list) and img_field:
        return _extract_image_url(img_field[0])
    if isinstance(img_field, dict):
        return img_field.get("url") or img_field.get("contentUrl")
    return None


def parse_json_ld_fields(ld: dict[str, Any], current_url: str) -> dict[str, Any]:
    """Normalize schema.org Product or ProductGroup JSON-LD into snapshot fields."""
    title = str(ld.get("name") or "").strip()
    image_url = _extract_image_url(ld.get("image"))
    mpn = ld.get("mpn") or ld.get("sku")
    variants: list[ProductVariant] = []

    has_variant = ld.get("hasVariant")
    if isinstance(has_variant, list) and has_variant:
        selected_price: float | None = None
        selected_stock: bool | None = None
        selected_stock_text: str | None = None
        selected_label: str | None = None
        selected_mpn: str | None = str(mpn) if mpn else None

        for var in has_variant:
            if not isinstance(var, dict):
                continue
            offers = var.get("offers")
            offer = offers[0] if isinstance(offers, list) and offers else (offers if isinstance(offers, dict) else {})
            v_price = parse_eur_price(offer.get("price"))
            v_in_stock, v_stock_text = _parse_availability(offer.get("availability"))
            v_url = offer.get("url") or var.get("url")
            v_mpn = str(var.get("mpn") or var.get("sku") or "") or None
            v_label = str(var.get("size") or var.get("color") or v_mpn or var.get("name") or "").strip()
            variants.append(
                ProductVariant(
                    label=v_label or "Variant",
                    price_eur=v_price,
                    in_stock=v_in_stock,
                    stock_text=v_stock_text,
                    url=v_url,
                    mpn=v_mpn,
                )
            )
            if v_url and v_url == current_url:
                selected_price = v_price
                selected_stock = v_in_stock
                selected_stock_text = v_stock_text
                selected_label = v_label
                selected_mpn = v_mpn or selected_mpn

        if selected_price is None and variants:
            # Prefer first in-stock variant or first variant with price
            chosen = next((v for v in variants if v.price_eur is not None and v.in_stock is not False), variants[0])
            selected_price = chosen.price_eur
            selected_stock = chosen.in_stock
            selected_stock_text = chosen.stock_text
            selected_label = chosen.label
            selected_mpn = chosen.mpn or selected_mpn

        return {
            "title": title,
            "price_eur": selected_price,
            "in_stock": selected_stock,
            "stock_text": selected_stock_text,
            "image_url": image_url,
            "mpn": selected_mpn,
            "variant_label": selected_label,
            "variants": variants,
        }

    # Standard Product with single Offer or list of Offers
    offers_raw = ld.get("offers")
    offers_list = offers_raw if isinstance(offers_raw, list) else ([offers_raw] if isinstance(offers_raw, dict) else [])
    for off in offers_list:
        if not isinstance(off, dict):
            continue
        if off.get("@type") == "AggregateOffer":
            o_price = parse_eur_price(off.get("lowPrice") or off.get("price"))
        else:
            o_price = parse_eur_price(off.get("price"))
        o_stock, o_stock_text = _parse_availability(off.get("availability"))
        parts = [str(off.get(k)).strip() for k in ("size", "color", "name") if off.get(k)]
        v_label = " / ".join(parts) if parts else None
        if v_label or o_price is not None:
            variants.append(
                ProductVariant(
                    label=v_label or "Default",
                    price_eur=o_price,
                    in_stock=o_stock,
                    stock_text=o_stock_text,
                    url=off.get("url"),
                    mpn=str(off.get("sku") or mpn or "") or None,
                )
            )

    first = variants[0] if variants else None
    return {
        "title": title,
        "price_eur": first.price_eur if first else None,
        "in_stock": first.in_stock if first else None,
        "stock_text": first.stock_text if first else None,
        "image_url": image_url,
        "mpn": str(mpn) if mpn else None,
        "variant_label": first.label if first and first.label != "Default" else None,
        "variants": variants,
    }


async def dismiss_common_cookies(page: Page) -> None:
    """Click common CMP accept buttons if visible without failing."""
    selectors = [
        "#onetrust-accept-btn-handler",
        "#cmpbntyestxt",
        ".cmpboxbtnyes",
        "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
        "button[data-testid='uc-accept-all-button']",
        "#didomi-notice-agree-button",
        "button:has-text('Accept all'):visible",
        "button:has-text('Accept All'):visible",
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if await loc.is_visible(timeout=800):
                await loc.click(timeout=2500)
                await page.wait_for_timeout(600)
                return
        except Exception:
            continue


class BaseStoreAdapter(ABC):
    """Abstract interface that every store adapter must implement."""

    store_id: str
    name: str
    base_url: str

    def __init__(
        self,
        *,
        store_id: str,
        name: str,
        base_url: str,
        shipping_rule: ShippingRuleConfig,
        browser_manager: BrowserSessionManager,
    ) -> None:
        self.store_id = store_id
        self.name = name
        self.base_url = base_url
        self.shipping_rule = shipping_rule
        self.browser_manager = browser_manager

    @abstractmethod
    async def ensure_portugal_context(self, page: Page) -> bool:
        """Ensure shipping country is set to Portugal (EUR, PT VAT 23%) and dismiss cookie banners."""

    @abstractmethod
    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        """Search by keyword or MPN/EAN and return normalized SearchResult items."""

    @abstractmethod
    async def get_product_details(self, url: str) -> ProductSnapshot:
        """Fetch live price, stock status, and variant details for a locked product URL."""

    def estimate_shipping_pt(self, items: list[CartItemForShipping]) -> ShippingEstimate:
        """Calculate shipping to Portugal based on configurable store rules."""
        return calculate_shipping_from_rule(self.store_id, self.shipping_rule, items)
