"""Bike24 store adapter."""

from __future__ import annotations

import logging
import re
from urllib.parse import quote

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

logger = logging.getLogger(__name__)

_BIKE24_SEARCH_WAIT_SELECTOR = (
    "a[href*='/p'][href*='.html'], "
    "[class*='product-tile' i], "
    "[data-testid*='product-tile' i], "
    "[data-testid*='product-card' i], "
    "article"
)

_BIKE24_SEARCH_EXTRACT_JS = r"""() => {
    const EUR_RE = /(?:€\s*\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})|\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})\s*€)/;
    const EUR_GLOBAL_RE = /(?:€\s*\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})|\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})\s*€)/g;
    const PRODUCT_PATH_RE = /\/p\d+\.html$/i;

    const cleanSpace = (s) => String(s || '').replace(/\u00a0/g, ' ').trim();

    const canonicalProductUrl = (rawHref) => {
        if (!rawHref) return '';
        try {
            const u = new URL(rawHref, location.origin);
            if (PRODUCT_PATH_RE.test(u.pathname)) {
                return u.origin + u.pathname;
            }
            return u.href;
        } catch {
            return rawHref;
        }
    };

    const distinctProductUrlsInside = (el) => {
        const urls = new Set();
        const anchors = el.matches && el.matches('a[href]')
            ? [el, ...el.querySelectorAll('a[href]')]
            : el.querySelectorAll('a[href]');
        for (const a of anchors) {
            try {
                const u = new URL(a.href, location.origin);
                if (PRODUCT_PATH_RE.test(u.pathname)) {
                    urls.add(u.origin + u.pathname);
                }
            } catch {
                // ignore malformed URL
            }
        }
        return urls;
    };

    const pickBestPrice = (container) => {
        const isStrike = (el) => {
            if (!el) return false;
            if (el.closest('s, del, strike')) return true;
            const cls = (el.className && typeof el.className === 'string') ? el.className : '';
            return /\b(old|strike|rrp|uvp|was|original|list|crossed)\b/i.test(cls);
        };

        const priceEls = container.querySelectorAll('[class*="price" i], [data-testid*="price" i]');
        for (const el of priceEls) {
            if (isStrike(el)) continue;
            const txt = cleanSpace(el.innerText || el.textContent || '');
            const m = txt.match(EUR_RE);
            if (m) return m[0];
        }

        const full = cleanSpace(container.innerText || '');
        const allMatches = full.match(EUR_GLOBAL_RE) || [];
        if (allMatches.length > 0) {
            // If both RRP and current price are present in text, current selling price is usually last
            return allMatches.length >= 2 && /\b(rrp|uvp|instead of|was)\b/i.test(full)
                ? allMatches[allMatches.length - 1]
                : allMatches[0];
        }
        return '';
    };

    const pickTitle = (container, anchorEl) => {
        const titleSelectors = [
            'h2',
            'h3',
            'h4',
            '[class*="title" i]',
            '[class*="name" i]',
            '[data-testid*="name" i]',
            '[data-testid*="title" i]',
        ];
        for (const sel of titleSelectors) {
            const el = container.querySelector(sel);
            const t = cleanSpace(el?.innerText || '');
            if (t.length > 4 && !EUR_RE.test(t) && !/^\d+\s*%$/.test(t)) {
                return t;
            }
        }
        const anchorAttr = cleanSpace(anchorEl?.getAttribute('title') || anchorEl?.getAttribute('aria-label') || '');
        if (anchorAttr.length > 4 && !EUR_RE.test(anchorAttr)) return anchorAttr;

        const anchorTxt = cleanSpace(anchorEl?.innerText || '');
        if (anchorTxt.length > 4 && !EUR_RE.test(anchorTxt)) return anchorTxt;

        const imgAlt = cleanSpace(container.querySelector('img')?.getAttribute('alt') || '');
        if (imgAlt.length > 4) return imgAlt;

        const lines = cleanSpace(container.innerText || '')
            .split('\n')
            .map(cleanSpace)
            .filter(Boolean);
        return (
            lines.find(
                (l) =>
                    l.length > 6 &&
                    !EUR_RE.test(l) &&
                    !/^(rrp|uvp|from|new|top|save|rated|\d+\s*%)$/i.test(l) &&
                    !/^(in stock|out of stock|delivery)/i.test(l)
            ) ||
            lines[0] ||
            ''
        );
    };

    const pickImage = (container) => {
        for (const img of container.querySelectorAll('img')) {
            const src =
                img.currentSrc ||
                img.getAttribute('src') ||
                img.getAttribute('data-src') ||
                img.getAttribute('data-lazy-src') ||
                '';
            if (src && !src.startsWith('data:image/')) return src;
        }
        return '';
    };

    const pickStock = (container) => {
        const lines = cleanSpace(container.innerText || '')
            .split('\n')
            .map(cleanSpace)
            .filter(Boolean);
        return (
            lines.find(
                (l) =>
                    l.length < 90 &&
                    /in stock|out of stock|not available|available|delivery|dispatch/i.test(l)
            ) || null
        );
    };

    const out = [];
    const seen = new Set();

    const recordCard = (container, anchorEl, requireCanonicalProductPath) => {
        const rawHref = anchorEl?.href || '';
        if (!rawHref) return;
        let pathname = '';
        try {
            pathname = new URL(rawHref, location.origin).pathname;
        } catch {
            return;
        }
        if (requireCanonicalProductPath && !PRODUCT_PATH_RE.test(pathname)) return;
        const canonUrl = canonicalProductUrl(rawHref);
        if (!canonUrl || seen.has(canonUrl)) return;

        const priceText = pickBestPrice(container);
        if (!priceText) return;
        const title = pickTitle(container, anchorEl);
        if (!title) return;

        seen.add(canonUrl);
        out.push({
            title: title.slice(0, 200),
            price_text: priceText,
            url: canonUrl,
            image_url: pickImage(container),
            stock_text: pickStock(container),
        });
    };

    // Strategy A: Find product anchors (/p<id>.html) and walk up to smallest single-product card containing a price
    for (const a of document.querySelectorAll('a[href]')) {
        let canon = '';
        try {
            const u = new URL(a.href, location.origin);
            if (!PRODUCT_PATH_RE.test(u.pathname)) continue;
            canon = u.origin + u.pathname;
        } catch {
            continue;
        }
        if (seen.has(canon)) continue;

        let card = a;
        let chosen = null;
        for (let depth = 0; depth < 6 && card; depth++) {
            const urlsInside = distinctProductUrlsInside(card);
            if (urlsInside.size > 1) break;
            if (EUR_RE.test(cleanSpace(card.innerText || ''))) {
                chosen = card;
                break;
            }
            card = card.parentElement;
        }
        if (chosen) {
            recordCard(chosen, a, true);
        }
    }

    // Strategy B: Broad tile selector fallback
    if (out.length === 0) {
        const sels = [
            '[data-testid*="product-tile" i]',
            '[data-testid*="product-card" i]',
            '[class*="product-tile" i]',
            '[class*="productTile"]',
            '[class*="product-card" i]',
            'article',
            'li[class*="product" i]',
        ];
        for (const sel of sels) {
            for (const node of document.querySelectorAll(sel)) {
                if (distinctProductUrlsInside(node).size > 1) continue;
                const a =
                    (node.matches('a[href]') ? node : null) ||
                    node.querySelector('a[href*="/p"][href*=".html"]') ||
                    node.querySelector('a[href*="/p"], a[href]') ||
                    node.closest('a[href]');
                recordCard(node, a, false);
            }
            if (out.length > 0) break;
        }
    }

    // Strategy C: JSON-LD ItemList fallback
    if (out.length === 0) {
        const extractList = (obj) => {
            if (!obj) return [];
            if (Array.isArray(obj)) return obj.flatMap(extractList);
            if (typeof obj !== 'object') return [];
            if (obj['@type'] === 'ItemList' && Array.isArray(obj.itemListElement)) {
                return obj.itemListElement;
            }
            if (Array.isArray(obj['@graph'])) return extractList(obj['@graph']);
            return [];
        };
        for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
            try {
                const parsed = JSON.parse(s.textContent || '');
                for (const entry of extractList(parsed)) {
                    const item = entry?.item || entry;
                    const name = cleanSpace(item?.name || '');
                    const rawUrl = item?.url || '';
                    const canon = canonicalProductUrl(rawUrl);
                    const offers = Array.isArray(item?.offers) ? item.offers[0] : item?.offers;
                    const pVal = offers?.price ?? offers?.lowPrice;
                    if (!name || !canon || seen.has(canon) || pVal === undefined || pVal === null) continue;
                    seen.add(canon);
                    out.push({
                        title: name.slice(0, 200),
                        price_text: String(pVal),
                        url: canon,
                        image_url: typeof item?.image === 'string' ? item.image : '',
                        stock_text: null,
                    });
                }
            } catch {
                // ignore malformed JSON-LD
            }
        }
    }

    return out;
}"""


@register_adapter("bike24")
class Bike24Adapter(BaseStoreAdapter):
    """Adapter for Bike24 (uses persisted manual session when Akamai blocks headless access)."""

    async def _wait_for_search_content(self, page: Page, timeout_ms: int = 10000) -> None:
        try:
            await page.wait_for_selector(_BIKE24_SEARCH_WAIT_SELECTOR, timeout=timeout_ms)
        except Exception:
            pass
        try:
            await page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 4000))
        except Exception:
            pass

    async def ensure_portugal_context(self, page: Page) -> bool:
        await dismiss_common_cookies(page)

        try:
            text_hit = await page.evaluate(
                """() => {
                    const hdr = document.querySelector('header')?.innerText || '';
                    return /portugal|\\bPT\\b/i.test(hdr);
                }"""
            )
            if text_hit:
                return True
        except Exception:
            pass

        # Attempt selecting Portugal from shipping country selector if present
        for opener in (
            "button[aria-label*='country' i]:visible",
            "button[aria-label*='shipping' i]:visible",
            "[data-testid*='country']:visible",
            "[class*='country-selector']:visible",
        ):
            try:
                loc = page.locator(opener).first
                if await loc.is_visible(timeout=1000):
                    await loc.click(timeout=3000)
                    await page.wait_for_timeout(800)
                    for pt_sel in (
                        "option:has-text('Portugal')",
                        "button:has-text('Portugal'):visible",
                        "a:has-text('Portugal'):visible",
                        "li:has-text('Portugal'):visible",
                    ):
                        pt_loc = page.locator(pt_sel).first
                        if await pt_loc.is_visible(timeout=1000):
                            await pt_loc.click(timeout=3000)
                            await page.wait_for_timeout(1200)
                            return True
            except Exception:
                continue

        return False

    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        async with self.browser_manager.open_page(self.store_id) as page:
            url = f"https://www.bike24.com/search-result?searchTerm={quote(query.strip())}"
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await self._wait_for_search_content(page, timeout_ms=10000)
            await detect_bot_block(page, self.store_id, resp.status if resp else None)

            await self.ensure_portugal_context(page)
            await self._wait_for_search_content(page, timeout_ms=4000)

            cards = await page.evaluate(_BIKE24_SEARCH_EXTRACT_JS)

            results: list[SearchResult] = []
            for card in cards[:limit]:
                stock_text = card.get("stock_text")
                in_stock = None
                if stock_text:
                    low = stock_text.lower()
                    in_stock = (
                        False
                        if ("out of stock" in low or "not available" in low)
                        else ("in stock" in low or "available" in low)
                    )
                results.append(
                    SearchResult(
                        store_id=self.store_id,
                        title=card["title"],
                        price_eur=parse_eur_price(card.get("price_text")),
                        in_stock=in_stock,
                        stock_text=stock_text,
                        product_url=card["url"],
                        image_url=card.get("image_url") or None,
                        vat_included_pt=True,
                    )
                )

            # Single-product redirect fallback (exact MPN/ID queries sometimes jump straight to /p<id>.html)
            if not results and re.search(r"/p\d+\.html", page.url, re.IGNORECASE):
                ld = await extract_json_ld_product(page)
                fields = parse_json_ld_fields(ld, page.url) if ld else {}
                dom = await page.evaluate(
                    """() => {
                        const h1 = document.querySelector('h1')?.innerText?.trim() || '';
                        const ogImg = document.querySelector('meta[property="og:image"]')?.getAttribute('content') || '';
                        const body = (document.body?.innerText || '').replace(/\\u00a0/g, ' ');
                        const lines = body.split('\\n').map(l => l.trim()).filter(Boolean);
                        const priceLine = lines.find(l => /(?:€\\s*\\d{1,4}(?:[.,]\\d{3})*(?:[.,]\\d{2})|\\d{1,4}(?:[.,]\\d{3})*(?:[.,]\\d{2})\\s*€)/.test(l)) || '';
                        const stockLine = lines.find(l => /in stock|out of stock|ready for dispatch|delivery/i.test(l)) || '';
                        return {h1, ogImg, priceLine, stockLine};
                    }"""
                )
                title = fields.get("title") or dom.get("h1")
                price = fields.get("price_eur") or parse_eur_price(dom.get("priceLine"))
                if title:
                    results.append(
                        SearchResult(
                            store_id=self.store_id,
                            title=title,
                            price_eur=price,
                            in_stock=fields.get("in_stock"),
                            stock_text=fields.get("stock_text") or dom.get("stockLine") or None,
                            product_url=page.url,
                            image_url=fields.get("image_url") or dom.get("ogImg") or None,
                            mpn=fields.get("mpn"),
                            variant_label=fields.get("variant_label"),
                            vat_included_pt=True,
                        )
                    )

            if not results:
                try:
                    title = await page.title()
                except Exception:
                    title = ""
                try:
                    diag = await page.evaluate(
                        """() => ({
                            p_links: document.querySelectorAll("a[href*='/p']").length,
                            total_links: document.querySelectorAll('a[href]').length,
                        })"""
                    )
                except Exception:
                    diag = {"p_links": -1, "total_links": -1}
                logger.warning(
                    "Bike24 search returned 0 results for %r (url=%s title=%r p_links=%s total_links=%s)",
                    query,
                    page.url,
                    title,
                    diag.get("p_links"),
                    diag.get("total_links"),
                )

            return results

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
                    const body = (document.body?.innerText || '').replace(/\\u00a0/g, ' ');
                    const lines = body.split('\\n').map(l => l.trim()).filter(Boolean);
                    const priceLine = lines.find(l => /(?:€\\s*\\d{1,4}(?:[.,]\\d{3})*(?:[.,]\\d{2})|\\d{1,4}(?:[.,]\\d{3})*(?:[.,]\\d{2})\\s*€)/.test(l)) || '';
                    const vatLine = lines.find(l => /\\b(vat|mwst|iva)\\b/i.test(l) && l.length < 120) || '';
                    const stockLine = lines.find(l => /in stock|out of stock|ready for dispatch|delivery/i.test(l)) || '';
                    return {h1, ogImg, priceLine, vatLine, stockLine};
                }"""
            )

            return ProductSnapshot(
                store_id=self.store_id,
                product_url=page.url,
                title=fields.get("title") or dom.get("h1") or "Bike24 Product",
                price_eur=fields.get("price_eur") or parse_eur_price(dom.get("priceLine")),
                in_stock=fields.get("in_stock"),
                stock_text=fields.get("stock_text") or dom.get("stockLine") or None,
                image_url=fields.get("image_url") or dom.get("ogImg") or None,
                mpn=fields.get("mpn"),
                variant_label=fields.get("variant_label"),
                variants=fields.get("variants") or [],
                vat_included_pt=True,
                raw_vat_text=dom.get("vatLine") or None,
            )
