"""Bike-Components store adapter."""

from __future__ import annotations

import re
from urllib.parse import quote_plus

from playwright.async_api import Page

from app.adapters.base import (
    BaseStoreAdapter,
    ProductSnapshot,
    SearchResult,
    detect_bot_block,
    dismiss_common_cookies,
    extract_json_ld_product,
    parse_eur_price,
    parse_json_ld_fields,
)
from app.adapters.registry import register_adapter

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.,][a-z0-9]+)?")
_ALPHA_NUM_SPLIT_RE = re.compile(r"^([a-z]{1,4})(\d{3,5})$")


def _extract_query_tokens(query: str) -> tuple[list[str], list[str]]:
    """Return (primary_tokens, bonus_numeric_tokens) from a user search query."""
    raw_tokens = _TOKEN_RE.findall(query.lower())
    primary: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        clean = tok.replace(",", ".")
        if len(clean) >= 2 and clean not in seen:
            seen.add(clean)
            primary.append(clean)
        # Split compact codes like gp5000 -> 5000 or 28mm -> 28
        m = _ALPHA_NUM_SPLIT_RE.match(clean)
        if m and m.group(2) not in seen:
            seen.add(m.group(2))
            primary.append(m.group(2))
        elif clean.endswith("mm") and clean[:-2].isdigit() and clean[:-2] not in seen:
            seen.add(clean[:-2])
            primary.append(clean[:-2])

    spec_tokens = [t for t in primary if any(c.isdigit() for c in t)]
    return primary, spec_tokens


def score_card_relevance(query: str, title: str, url: str = "") -> tuple[int, int]:
    """Score (spec_token_matches, total_token_matches) for a product card."""
    primary, spec_tokens = _extract_query_tokens(query)
    if not primary:
        return (0, 0)
    haystack = f"{title} {url}".lower()
    spec_hits = sum(1 for t in spec_tokens if t in haystack)
    total_hits = sum(1 for t in primary if t in haystack)
    return (spec_hits, total_hits)


def rank_and_filter_cards(query: str, cards: list[dict], limit: int) -> list[dict]:
    """Deduplicate by URL, filter irrelevant noise when matches exist, and sort by relevance."""
    deduped: list[dict] = []
    seen_urls: set[str] = set()
    for card in cards:
        url = (card.get("url") or "").strip()
        title = (card.get("title") or "").strip()
        if not url or not title or url in seen_urls:
            continue
        seen_urls.add(url)
        deduped.append(card)

    if not deduped:
        return []

    scored = [
        (score_card_relevance(query, card["title"], card["url"]), idx, card)
        for idx, card in enumerate(deduped)
    ]
    max_total = max(s[0][1] for s in scored)
    if max_total > 0:
        scored = [item for item in scored if item[0][1] > 0]

    scored.sort(key=lambda item: (-item[0][0], -item[0][1], item[1]))
    return [item[2] for item in scored[:limit]]


@register_adapter("bike_components")
class BikeComponentsAdapter(BaseStoreAdapter):
    """Adapter for bike-components.com (/en-eu), verified PT GeoIP & ProductGroup JSON-LD."""

    async def ensure_portugal_context(self, page: Page) -> bool:
        await dismiss_common_cookies(page)

        # Check GeoIP endpoint & currency storage inside current browser context
        try:
            geo = await page.evaluate(
                """async () => {
                    let country = null;
                    try {
                        const r = await fetch('/api/geo-ip');
                        if (r.ok) {
                            const j = await r.json();
                            country = j.country || null;
                        }
                    } catch (e) {}
                    const cur = localStorage.getItem('ins-current-currency') || '';
                    return {country, cur, url: location.href};
                }"""
            )
            if geo.get("country") == "PT" and "EUR" in str(geo.get("cur")):
                return True
        except Exception:
            pass

        # Fallback check: EU shop path + EUR currency
        if "/en-eu" in page.url:
            try:
                cookies = await page.context.cookies()
                if any(c.get("name") == "country_shop_id" for c in cookies):
                    return True
            except Exception:
                pass
        return "/en-eu" in page.url

    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        async with self.browser_manager.open_page(self.store_id) as page:
            # 1) Use the site's own search flyout + Enter so query-intent redirects
            #    (e.g. "rockshox coil spring 57.5-65" -> /c/components/rear-suspension/coils) trigger.
            resp = await page.goto(self.base_url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(1200)
            await detect_bot_block(page, self.store_id, resp.status if resp else None)
            await self.ensure_portugal_context(page)

            primary_cards: list[dict] = []
            try:
                btn = page.locator("button:has-text('Find everything for your bike'):visible").first
                if await btn.is_visible(timeout=2000):
                    await btn.click(timeout=3000)
                    await page.wait_for_timeout(400)
                    inp = page.locator("[data-testid='search-flyout-input']:visible").first
                    if await inp.is_visible(timeout=2000):
                        await inp.fill(query, timeout=3000)
                        await page.wait_for_timeout(1400)
                        await inp.press("Enter", timeout=3000)
                        try:
                            await page.wait_for_load_state("domcontentloaded", timeout=15000)
                        except Exception:
                            pass
                        await page.wait_for_timeout(2200)
                        primary_cards = await self._extract_cards(page)
            except Exception:
                primary_cards = []

            # 2) If interactive Enter yielded no cards or landed on a generic brand listing (/c/brands/)
            #    without strong model/spec matches, also query /en-eu/search?filters[term]=...
            best_primary_spec = max(
                (score_card_relevance(query, c["title"], c["url"])[0] for c in primary_cards),
                default=0,
            )
            need_term_search = (
                not primary_cards
                or ("/c/brands/" in page.url and best_primary_spec == 0)
                or best_primary_spec == 0
            )
            term_cards: list[dict] = []
            if need_term_search:
                search_url = (
                    f"https://www.bike-components.com/en-eu/search?filters[term]={quote_plus(query)}"
                )
                resp2 = await page.goto(search_url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(1800)
                await detect_bot_block(page, self.store_id, resp2.status if resp2 else None)
                term_cards = await self._extract_cards(page)

            ranked = rank_and_filter_cards(query, primary_cards + term_cards, limit=limit)

            results: list[SearchResult] = []
            for card in ranked:
                href = card.get("url") or ""
                title = (card.get("title") or "").strip()
                stock_text = card.get("stock_text")
                in_stock: bool | None = None
                if stock_text:
                    low = stock_text.lower()
                    if "available" in low or "in stock" in low or "delivery" in low:
                        in_stock = True
                    elif "out of stock" in low or "not available" in low:
                        in_stock = False
                results.append(
                    SearchResult(
                        store_id=self.store_id,
                        title=title,
                        price_eur=parse_eur_price(card.get("price_text")),
                        in_stock=in_stock,
                        stock_text=stock_text,
                        product_url=href,
                        image_url=card.get("image_url") or None,
                        variant_label=card.get("variant_label") or None,
                        vat_included_pt=True,
                    )
                )
            return results

    async def _extract_cards(self, page: Page) -> list[dict]:
        return await page.evaluate(
            """() => {
                const cards = [];
                const seen = new Set();
                const root = document.querySelector('main') || document;
                const nodes = root.querySelectorAll('[data-testid*="product"]');
                for (const node of nodes) {
                    const text = (node.innerText || '').trim();
                    if (!text || text.length < 6) continue;
                    const priceMatch = text.match(/(?:€\\s*\\d+[.,]\\d{2}|\\d+[.,]\\d{2}\\s*€)/);
                    if (!priceMatch) continue;
                    const a = node.querySelector('a[href*="/p/"]');
                    const href = a ? a.href : '';
                    if (!href || seen.has(href)) continue;
                    seen.add(href);
                    const lines = text.split('\\n').map(l => l.trim()).filter(Boolean);
                    const title = lines.find(
                        l => l.length > 6 && !/€|reduced price|best price|new in|rated|^from$/i.test(l)
                    ) || lines[0] || '';
                    if (!title) continue;
                    const stockLine = lines.find(l => /available|stock|delivery/i.test(l)) || null;
                    const img = node.querySelector('img')?.src || '';
                    cards.push({
                        title,
                        price_text: priceMatch[0],
                        url: href,
                        image_url: img,
                        stock_text: stockLine,
                        variant_label: null,
                    });
                }
                return cards;
            }"""
        )

    async def get_product_details(self, url: str) -> ProductSnapshot:
        async with self.browser_manager.open_page(self.store_id) as page:
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(1500)
            await detect_bot_block(page, self.store_id, resp.status if resp else None)
            await self.ensure_portugal_context(page)

            ld = await extract_json_ld_product(page)
            fields = parse_json_ld_fields(ld, page.url) if ld else {}

            dom = await page.evaluate(
                """() => {
                    const h1 = document.querySelector('h1')?.innerText?.trim() || '';
                    const ogImg = document.querySelector('meta[property="og:image"]')?.getAttribute('content') || '';
                    const body = document.body?.innerText || '';
                    const lines = body.split('\\n').map(l => l.trim()).filter(Boolean);
                    const priceLine = lines.find(l => /^(?:€\\s*\\d+[.,]\\d{2}|\\d+[.,]\\d{2}\\s*€)$/.test(l)) || '';
                    const vatLine = lines.find(l => /incl\\.?\\s*vat/i.test(l)) || '';
                    const stockLine = lines.find(l => /available immediately|in stock|out of stock|delivery in/i.test(l)) || '';
                    return {h1, ogImg, priceLine, vatLine, stockLine};
                }"""
            )

            title = fields.get("title") or dom.get("h1") or "Bike-Components Product"
            price = fields.get("price_eur") or parse_eur_price(dom.get("priceLine"))
            stock_text = dom.get("stockLine") or fields.get("stock_text")
            in_stock = fields.get("in_stock")
            if in_stock is None and stock_text:
                low = stock_text.lower()
                if "available" in low or "in stock" in low:
                    in_stock = True
                elif "out of stock" in low:
                    in_stock = False

            return ProductSnapshot(
                store_id=self.store_id,
                product_url=page.url,
                title=title,
                price_eur=price,
                in_stock=in_stock,
                stock_text=stock_text,
                image_url=fields.get("image_url") or dom.get("ogImg") or None,
                mpn=fields.get("mpn"),
                variant_label=fields.get("variant_label"),
                variants=fields.get("variants") or [],
                vat_included_pt=True,
                raw_vat_text=dom.get("vatLine") or None,
            )
