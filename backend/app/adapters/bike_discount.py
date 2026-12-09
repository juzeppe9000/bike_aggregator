"""Bike-Discount store adapter."""

from __future__ import annotations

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

_BIKE_DISCOUNT_PRICE_HELPERS_JS = r"""
    const EUR_RE = /(?:€\s*\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})|\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})\s*€)/;
    const EUR_GLOBAL_RE = /(?:€\s*\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})|\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})\s*€)/g;
    const NON_SELLING_CLASS_RE = /^(?:list-price.*|.*(?:pseudo|rrp|uvp|old[-_]?price|strike|crossed|reference[-_]?price|unit[-_]?price|price[-_]?unit).*)$/i;
    const RRP_OR_UNIT_LINE_RE = /\b(?:rrp|uvp|list\s*price|instead\s*of|was)\b|\/\s*(?:l|kg|g|ml|m|100\s*[gml])\b/i;
    const INLINE_RRP_RE = /(?:rrp|uvp|list\s*price|instead\s*of|was)\*?\s*:?\s*(?:€\s*\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})|\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})\s*€)/gi;
    const INLINE_UNIT_RE = /(?:€\s*\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})|\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})\s*€)\s*\/\s*(?:l|kg|g|ml|m|100\s*[gml])\b/gi;
    const FROM_RE = /\b(?:from|ab)\b/i;

    const cleanSpace = (s) => String(s || '').replace(/[\u00a0\s]+/g, ' ').trim();

    const isNonSellingEl = (el) => {
        if (!el || el.nodeType !== 1) return false;
        const tag = (el.tagName || '').toLowerCase();
        if (tag === 's' || tag === 'del' || tag === 'strike') return true;
        if (el.classList) {
            for (const cls of el.classList) {
                // Explicitly keep Shopware's wrapper class `with-list-price`
                if (NON_SELLING_CLASS_RE.test(cls)) return true;
            }
        }
        return false;
    };

    const stripNonSellingNodes = (clone) => {
        if (!clone || clone.nodeType !== 1) return;
        const toRemove = [];
        for (const el of clone.querySelectorAll('*')) {
            if (isNonSellingEl(el)) {
                toRemove.push(el);
                continue;
            }
            const txt = cleanSpace(el.textContent || '');
            if (
                txt.length > 0 &&
                txt.length < 100 &&
                el.children.length <= 2 &&
                /^(?:rrp|uvp|list\s*price|instead\s*of|was)\b/i.test(txt)
            ) {
                const matches = txt.match(EUR_GLOBAL_RE) || [];
                if (matches.length <= 1) {
                    toRemove.push(el);
                }
            }
        }
        for (const el of toRemove) {
            el.remove();
        }
    };

    const extractPriceFromText = (rawText) => {
        const noRrp = cleanSpace(
            String(rawText || '')
                .replace(/\u00a0/g, ' ')
                .replace(INLINE_RRP_RE, ' ')
                .replace(INLINE_UNIT_RE, ' ')
        );
        const m = noRrp.match(EUR_RE);
        return m ? m[0] : '';
    };

    const extractSellingPrice = (rootEl) => {
        if (!rootEl) return { price_text: '', is_from: false };

        const prioritySelectors = [
            '.product-detail-price',
            '.product-price',
            '.price--default',
            '.price--discount',
            '[itemprop="price"]',
            '[data-testid*="price" i]',
        ];

        const candidates = [];
        for (const sel of prioritySelectors) {
            if (rootEl.matches && rootEl.matches(sel)) candidates.push(rootEl);
            for (const el of rootEl.querySelectorAll(sel)) {
                candidates.push(el);
            }
        }

        for (const el of candidates) {
            if (isNonSellingEl(el)) continue;
            if (el.closest && el.closest('s, del, strike')) continue;
            const clone = el.cloneNode(true);
            stripNonSellingNodes(clone);
            const raw = cleanSpace(clone.textContent || '');
            const priceText = extractPriceFromText(raw);
            if (priceText) {
                const origText = cleanSpace(el.textContent || '');
                return {
                    price_text: priceText,
                    is_from: FROM_RE.test(raw) || FROM_RE.test(origText),
                };
            }
            const contentAttr = el.getAttribute && el.getAttribute('content');
            if (contentAttr && /^\d+(?:[.,]\d{1,2})?$/.test(contentAttr.trim())) {
                return {
                    price_text: `${contentAttr.trim()} €`,
                    is_from: FROM_RE.test(cleanSpace(el.textContent || '')),
                };
            }
        }

        // Line-based live DOM fallback (filtering out RRP / UVP / unit-price lines)
        const liveLines = String(rootEl.innerText || '')
            .replace(/\u00a0/g, ' ')
            .split('\n')
            .map((l) => l.trim())
            .filter(Boolean);
        const sellingLines = liveLines.filter((l) => EUR_RE.test(l) && !RRP_OR_UNIT_LINE_RE.test(l));
        const fromLine = sellingLines.find((l) => FROM_RE.test(l));
        if (fromLine) {
            const m = fromLine.match(EUR_RE);
            if (m) return { price_text: m[0], is_from: true };
        }
        if (sellingLines.length > 0) {
            const m = sellingLines[0].match(EUR_RE);
            if (m) return { price_text: m[0], is_from: FROM_RE.test(sellingLines[0]) };
        }

        // Last resort: stripped full-root clone
        const rootClone = rootEl.cloneNode(true);
        stripNonSellingNodes(rootClone);
        const cloneText = cleanSpace(rootClone.textContent || '');
        const clonePrice = extractPriceFromText(cloneText);
        if (clonePrice) {
            return {
                price_text: clonePrice,
                is_from: FROM_RE.test(cloneText),
            };
        }

        return { price_text: '', is_from: false };
    };
"""

_BIKE_DISCOUNT_SEARCH_EXTRACT_JS = (
    "() => {\n"
    + _BIKE_DISCOUNT_PRICE_HELPERS_JS
    + r"""
    const out = [];
    const seen = new Set();
    const sels = [
        '.card.product-box',
        '.product-box',
        '.product--box',
        '[class*="product-item"]',
        'article',
    ];
    for (const sel of sels) {
        for (const node of document.querySelectorAll(sel)) {
            const a =
                node.querySelector('a.product-name, a.product--title') ||
                node.querySelector('a[href]');
            const href = a ? a.href : '';
            if (!href || seen.has(href)) continue;

            const priceInfo = extractSellingPrice(node);
            if (!priceInfo.price_text) continue;

            seen.add(href);
            const rawLines = String(node.innerText || '')
                .replace(/\u00a0/g, ' ')
                .split('\n')
                .map((l) => l.trim())
                .filter(Boolean);
            const title =
                cleanSpace(a?.innerText || '') ||
                cleanSpace(a?.getAttribute('title') || '') ||
                rawLines.find(
                    (l) =>
                        l.length > 6 &&
                        !EUR_RE.test(l) &&
                        !RRP_OR_UNIT_LINE_RE.test(l) &&
                        !/^(new|top|sale|-\d+%|\d+\s*%)$/i.test(l)
                ) ||
                '';
            if (!title) continue;

            const imgEl = node.querySelector('img');
            const imgSrc =
                imgEl?.currentSrc ||
                imgEl?.getAttribute('src') ||
                imgEl?.getAttribute('data-src') ||
                '';

            out.push({
                title: title.slice(0, 200),
                price_text: priceInfo.price_text,
                is_from: priceInfo.is_from,
                url: href,
                image_url: imgSrc && !imgSrc.startsWith('data:image/') ? imgSrc : '',
                stock_text:
                    rawLines.find(
                        (l) => l.length < 90 && /stock|available|delivery/i.test(l)
                    ) || null,
            });
        }
        if (out.length > 0) break;
    }
    return out;
}"""
)

_BIKE_DISCOUNT_DETAIL_DOM_JS = (
    "() => {\n"
    + _BIKE_DISCOUNT_PRICE_HELPERS_JS
    + r"""
    const h1 = cleanSpace(document.querySelector('h1')?.innerText || '');
    const ogImg =
        document.querySelector('meta[property="og:image"]')?.getAttribute('content') || '';
    const detailRoot =
        document.querySelector('.product-detail-buy, .product-detail, main') || document.body;
    const priceInfo = extractSellingPrice(detailRoot);
    const body = String(document.body?.innerText || '').replace(/\u00a0/g, ' ');
    const lines = body
        .split('\n')
        .map((l) => l.trim())
        .filter(Boolean);
    const vatLine =
        lines.find((l) => /\b(vat|mwst|iva)\b/i.test(l) && l.length < 120) || '';
    const stockLine =
        lines.find((l) =>
            /in stock|out of stock|ready for dispatch|delivery/i.test(l)
        ) || '';
    return {
        h1,
        ogImg,
        priceLine: priceInfo.price_text,
        isFrom: priceInfo.is_from,
        vatLine,
        stockLine,
    };
}"""
)


@register_adapter("bike_discount")
class BikeDiscountAdapter(BaseStoreAdapter):
    """Adapter for Bike-Discount (uses persisted manual session when Cloudflare blocks headless access)."""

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

        for opener in (
            "[class*='delivery-country']:visible",
            "a[title*='country' i]:visible",
            "button[title*='country' i]:visible",
            "[class*='country'] button:visible",
        ):
            try:
                loc = page.locator(opener).first
                if await loc.is_visible(timeout=1000):
                    await loc.click(timeout=3000)
                    await page.wait_for_timeout(800)
                    select_loc = page.locator("select:visible").first
                    if await select_loc.is_visible(timeout=1000):
                        opts = await select_loc.locator("option").all_inner_texts()
                        pt_opt = next((o for o in opts if "portugal" in o.lower()), None)
                        if pt_opt:
                            await select_loc.select_option(label=pt_opt.strip(), timeout=3000)
                            await page.wait_for_timeout(1200)
                            return True
            except Exception:
                continue

        return False

    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        async with self.browser_manager.open_page(self.store_id) as page:
            url = f"https://www.bike-discount.de/en/search?search={quote_plus(query)}"
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(1800)
            await detect_bot_block(page, self.store_id, resp.status if resp else None)
            await self.ensure_portugal_context(page)

            cards = await page.evaluate(_BIKE_DISCOUNT_SEARCH_EXTRACT_JS)

            results: list[SearchResult] = []
            for card in cards[:limit]:
                stock_text = card.get("stock_text")
                in_stock = None
                if stock_text:
                    low = stock_text.lower()
                    in_stock = (
                        False
                        if "out of stock" in low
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
                        variant_label="From (multiple options)" if card.get("is_from") else None,
                        vat_included_pt=True,
                    )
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
            dom = await page.evaluate(_BIKE_DISCOUNT_DETAIL_DOM_JS)

            return ProductSnapshot(
                store_id=self.store_id,
                product_url=page.url,
                title=fields.get("title") or dom.get("h1") or "Bike-Discount Product",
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
