#!/usr/bin/env python3
"""Phase 1 Playwright verification spike for target EU bike parts stores."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urljoin

from playwright.async_api import Page, Response, async_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
PROFILE_BASE = ROOT_DIR / "data" / "spike_profiles"
REPORT_PATH = ROOT_DIR / "data" / "spike_report.json"

STORES: dict[str, dict[str, str]] = {
    "bikeinn": {
        "name": "Bikeinn (Tradeinn)",
        "url": "https://www.tradeinn.com/bikeinn/en",
    },
    "bike24": {
        "name": "Bike24",
        "url": "https://www.bike24.com/",
    },
    "bike_discount": {
        "name": "Bike-Discount",
        "url": "https://www.bike-discount.de/en",
    },
    "bike_components": {
        "name": "Bike-Components",
        "url": "https://www.bike-components.com/en-eu",
    },
}

LOCALE_KEY_RE = re.compile(
    r"country|locale|ship|deliver|currency|vat|lang|region|zone|store|land|mwst|iva",
    re.IGNORECASE,
)

BOT_TITLE_MARKERS = [
    "just a moment",
    "attention required",
    "access denied",
    "verify you are human",
    "security check",
    "human verification",
    "pardon our interruption",
    "robot or human",
]

BOT_HTML_MARKERS: list[tuple[str, str]] = [
    ("cloudflare_turnstile", "cf-turnstile"),
    ("cloudflare_challenge", "challenge-platform"),
    ("cloudflare_ray_block", "cf-error-details"),
    ("cloudflare_just_a_moment", "just a moment..."),
    ("datadome", "datadome"),
    ("perimeterx", "px-captcha"),
    ("akamai_access_denied", "access denied"),
    ("recaptcha", "g-recaptcha"),
    ("hcaptcha", "h-captcha"),
    ("generic_captcha", "verify you are human"),
]


async def detect_bot_protection(page: Page, status: int | None) -> dict[str, Any]:
    """Check HTTP status, title, and DOM/HTML markers for bot challenges."""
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

    title_lower = title.lower()
    html_lower = html.lower()

    matched_markers: list[str] = []
    if status in (403, 429, 503):
        matched_markers.append(f"http_status_{status}")

    for marker in BOT_TITLE_MARKERS:
        if marker in title_lower:
            matched_markers.append(f"title:{marker}")

    for label, needle in BOT_HTML_MARKERS:
        if needle in html_lower:
            matched_markers.append(f"html:{label}")

    # Check iframe sources for Turnstile / DataDome / captcha without interacting
    try:
        iframe_srcs = await page.evaluate(
            """() => Array.from(document.querySelectorAll('iframe'))
                .map(f => f.src || '').filter(Boolean).slice(0, 15)"""
        )
        for src in iframe_srcs:
            low = src.lower()
            if any(k in low for k in ("turnstile", "captcha", "datadome", "challenge")):
                matched_markers.append(f"iframe:{src[:120]}")
    except Exception:
        pass

    # Distinguish hard blocks from pages that merely embed passive recaptcha Enterprise scripts
    hard_block_signals = [
        m
        for m in matched_markers
        if m.startswith("http_status_")
        or m.startswith("title:")
        or "cloudflare" in m
        or "datadome" in m
        or "perimeterx" in m
        or "akamai" in m
        or "generic_captcha" in m
        or (m.startswith("iframe:") and "recaptcha/enterprise/anchor" not in m)
    ]
    blocked = bool(hard_block_signals)

    return {
        "blocked": blocked,
        "http_status": status,
        "title": title,
        "markers": matched_markers,
        "hard_block_signals": hard_block_signals,
    }


async def capture_locale_state(page: Page) -> dict[str, Any]:
    """Collect relevant cookies, localStorage keys, and visible country/VAT text."""
    cookies = await page.context.cookies()
    relevant_cookies = [
        {
            "name": c["name"],
            "value": (c["value"][:120] + "...") if len(c["value"]) > 120 else c["value"],
            "domain": c.get("domain", ""),
            "path": c.get("path", ""),
        }
        for c in cookies
        if LOCALE_KEY_RE.search(c["name"]) or LOCALE_KEY_RE.search(c["value"])
    ]

    try:
        ls_items = await page.evaluate(
            """() => {
                const out = {};
                try {
                    for (let i = 0; i < localStorage.length; i++) {
                        const k = localStorage.key(i);
                        const v = localStorage.getItem(k) || '';
                        out[k] = v.length > 200 ? v.slice(0, 200) + '...' : v;
                    }
                } catch (e) {}
                return out;
            }"""
        )
    except Exception:
        ls_items = {}

    relevant_ls = {
        k: v
        for k, v in ls_items.items()
        if LOCALE_KEY_RE.search(k) or LOCALE_KEY_RE.search(str(v))
    }

    try:
        visible_indicators = await page.evaluate(
            """() => {
                const results = [];
                const re = /portugal|germany|deutschland|spain|shipping to|deliver|delivery|country|vat|mwst|iva|€|eur/i;
                const els = document.querySelectorAll('header a, header button, header span, header div, footer a, footer button, footer span, [class*="country"], [class*="ship"], [class*="locale"], [id*="country"], [data-testid*="country"]');
                const seen = new Set();
                for (const el of els) {
                    const txt = (el.innerText || '').trim().replace(/\\s+/g, ' ');
                    if (!txt || txt.length > 140) continue;
                    if (re.test(txt) && !seen.has(txt)) {
                        seen.add(txt);
                        results.push({
                            tag: el.tagName.toLowerCase(),
                            id: el.id || '',
                            cls: (typeof el.className === 'string' ? el.className : '').slice(0, 80),
                            text: txt
                        });
                    }
                    if (results.length >= 20) break;
                }
                return results;
            }"""
        )
    except Exception:
        visible_indicators = []

    return {
        "url": page.url,
        "cookie_count": len(cookies),
        "relevant_cookies": relevant_cookies,
        "relevant_local_storage": relevant_ls,
        "visible_indicators": visible_indicators,
    }


async def handle_cookie_banner(page: Page) -> dict[str, Any]:
    """Detect common CMP banners and click an accept/essential button if present."""
    detected: list[str] = []
    clicked: str | None = None

    try:
        cmp_check = await page.evaluate(
            """() => {
                const found = [];
                if (document.querySelector('#usercentrics-root')) found.push('Usercentrics');
                if (document.querySelector('#onetrust-banner-sdk, #onetrust-consent-sdk')) found.push('OneTrust');
                if (document.querySelector('#didomi-host, .didomi-popup-container')) found.push('Didomi');
                if (document.querySelector('#CybotCookiebotDialog')) found.push('Cookiebot');
                if (document.querySelector('[class*="cookiefirst"], #cookiefirst-root')) found.push('CookieFirst');
                if (document.querySelector('[id*="cookie"], [class*="cookie-banner"], [class*="consent"]')) found.push('GenericCookieDOM');
                return found;
            }"""
        )
        detected = cmp_check or []
    except Exception:
        pass

    candidate_selectors = [
        "#onetrust-accept-btn-handler",
        "#didomi-notice-agree-button",
        "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
        "button[data-testid='uc-accept-all-button']",
        "#usercentrics-root button[data-testid='uc-accept-all-button']",
        "button:has-text('Accept all')",
        "button:has-text('Accept All')",
        "button:has-text('Agree and close')",
        "button:has-text('I agree')",
        "button:has-text('Accept cookies')",
        "button:has-text('Allow all')",
        "button:has-text('Save & Continue')",
        "button:has-text('Accept')",
    ]

    for sel in candidate_selectors:
        try:
            loc = page.locator(sel).first
            if await loc.is_visible(timeout=1200):
                await loc.click(timeout=3000)
                clicked = sel
                await page.wait_for_timeout(1200)
                break
        except Exception:
            continue

    return {"detected_cmp": detected, "clicked_selector": clicked}


async def extract_products_and_vat(page: Page) -> dict[str, Any]:
    """Extract candidate product cards/links, EUR prices, stock text, and VAT notices."""
    try:
        data = await page.evaluate(
            """() => {
                const bodyText = (document.body && document.body.innerText) || '';
                const vatMatches = [];
                const vatRe = /(incl\\.?\\s*\\d+%?\\s*vat|incl\\.?\\s*vat|plus shipping|excl\\.?\\s*shipping|iva\\s*inclu|mwst|vat\\s*included|including\\s+\\d+%)/ig;
                let m;
                while ((m = vatRe.exec(bodyText)) !== null && vatMatches.length < 8) {
                    const start = Math.max(0, m.index - 25);
                    const end = Math.min(bodyText.length, m.index + m[0].length + 35);
                    vatMatches.push(bodyText.slice(start, end).replace(/\\s+/g, ' ').trim());
                }

                // Generic product card extraction
                const cardSelectors = [
                    '[data-testid*="product"]',
                    '[class*="product-item"]',
                    '[class*="product-card"]',
                    '[class*="product-tile"]',
                    'article',
                    'li[class*="item"]',
                    '.products-grid > div',
                    '.product-list > div',
                ];
                const products = [];
                const seenUrls = new Set();

                for (const sel of cardSelectors) {
                    const nodes = document.querySelectorAll(sel);
                    for (const node of nodes) {
                        const text = (node.innerText || '').trim();
                        if (!text || text.length < 10 || text.length > 800) continue;
                        const priceMatch = text.match(/(?:€\\s*\\d+[.,]\\d{2}|\\d+[.,]\\d{2}\\s*€)/);
                        if (!priceMatch) continue;
                        const linkEl = node.querySelector('a[href]');
                        const href = linkEl ? linkEl.href : '';
                        if (!href || seenUrls.has(href)) continue;
                        seenUrls.add(href);
                        const lines = text.split('\\n').map(l => l.trim()).filter(Boolean);
                        products.push({
                            selector: sel,
                            title: lines.find(l => l.length > 8 && !/€/.test(l)) || lines[0] || '',
                            price_text: priceMatch[0],
                            url: href,
                            snippet: lines.slice(0, 6).join(' | '),
                        });
                        if (products.length >= 5) break;
                    }
                    if (products.length >= 3) break;
                }

                return {
                    url: location.href,
                    title: document.title,
                    vat_snippets: Array.from(new Set(vatMatches)),
                    products: products.slice(0, 3),
                };
            }"""
        )
        return data
    except Exception as exc:
        return {"error": str(exc)}


async def extract_single_product_info(page: Page, product_url: str) -> dict[str, Any]:
    """Visit a product URL to inspect exact price, stock, and VAT text."""
    try:
        resp = await page.goto(product_url, wait_until="domcontentloaded", timeout=25000)
        await page.wait_for_timeout(1500)
        status = resp.status if resp else None
        bot = await detect_bot_protection(page, status)
        if bot["blocked"]:
            return {"url": product_url, "bot_protection": bot}
        info = await page.evaluate(
            """() => {
                const h1 = document.querySelector('h1');
                const title = h1 ? h1.innerText.trim() : document.title;
                const body = (document.body && document.body.innerText) || '';
                const prices = body.match(/(?:€\\s*\\d+[.,]\\d{2}|\\d+[.,]\\d{2}\\s*€)/g) || [];
                const vatLines = body.split('\\n')
                    .map(l => l.trim())
                    .filter(l => /vat|iva|mwst|shipping|delivery|portugal/i.test(l) && l.length < 140)
                    .slice(0, 10);
                const stockLines = body.split('\\n')
                    .map(l => l.trim())
                    .filter(l => /in stock|available|dispatch|delivery|out of stock|ready/i.test(l) && l.length < 100)
                    .slice(0, 6);
                return {
                    url: location.href,
                    title,
                    first_prices: prices.slice(0, 8),
                    vat_lines: vatLines,
                    stock_lines: stockLines,
                };
            }"""
        )
        info["http_status"] = status
        return info
    except Exception as exc:
        return {"url": product_url, "error": str(exc)}


async def run_search_probe(page: Page, store_id: str, query: str) -> dict[str, Any]:
    """Perform a search on the store and capture DOM results + XHR JSON responses."""
    xhr_hits: list[dict[str, Any]] = []

    async def on_response(resp: Response) -> None:
        try:
            ctype = resp.headers.get("content-type", "")
            u = resp.url
            if "json" in ctype.lower() and not any(
                skip in u.lower() for skip in ("google", "facebook", "doubleclick", "bing", "onetrust", "cookielaw")
            ):
                entry: dict[str, Any] = {"url": u[:200], "status": resp.status}
                try:
                    data = await resp.json()
                    if isinstance(data, dict):
                        entry["keys"] = list(data.keys())[:15]
                        if "sr.tradeinn.com" in u or "geo-ip" in u:
                            entry["sample"] = json.dumps(data, ensure_ascii=False)[:1200]
                            if resp.request.post_data:
                                entry["post_data"] = resp.request.post_data[:500]
                    elif isinstance(data, list):
                        entry["list_len"] = len(data)
                except Exception:
                    pass
                xhr_hits.append(entry)
        except Exception:
            pass

    page.on("response", on_response)
    method_used = ""
    try:
        # Store-specific search openers (modals / overlays)
        if store_id == "bike_components":
            for opener in [
                "button:has-text('Find everything for your bike'):visible",
                "[data-testid='main-nav-search-link']:visible",
            ]:
                try:
                    loc = page.locator(opener).first
                    if await loc.is_visible(timeout=1200):
                        await loc.click(timeout=4000)
                        await page.wait_for_timeout(800)
                        break
                except Exception:
                    continue
        elif store_id == "bikeinn":
            for opener in [
                "#buscador_texto:visible",
                "#lupa_buscador:visible",
                "input[type='search']:visible",
                "[class*='search'] input:visible",
                "button[aria-label*='search' i]:visible",
            ]:
                try:
                    loc = page.locator(opener).first
                    if await loc.is_visible(timeout=1200):
                        await loc.click(timeout=4000)
                        await page.wait_for_timeout(600)
                        break
                except Exception:
                    continue

        # Try finding visible search box
        search_selectors = [
            "#buscador_texto:visible",
            "input[type='search']:visible",
            "input[name='q']:visible",
            "input[name='term']:visible",
            "input[name='keywords']:visible",
            "input[name='search']:visible",
            "input[name='query']:visible",
            "input[name='sSearch']:visible",
            "input[placeholder*='Search' i]:visible",
            "input[placeholder*='Find' i]:visible",
            "input[aria-label*='Search' i]:visible",
            "input:visible",
        ]
        submitted = False
        for sel in search_selectors:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=1200):
                    await loc.click(timeout=4000)
                    await loc.fill(query, timeout=4000)
                    await page.wait_for_timeout(800)
                    await loc.press("Enter", timeout=4000)
                    try:
                        await page.wait_for_load_state("domcontentloaded", timeout=15000)
                    except Exception:
                        pass
                    await page.wait_for_timeout(3000)
                    method_used = f"input:{sel}"
                    submitted = True
                    break
            except Exception:
                continue

        if not submitted:
            # Fallback search URLs
            q_enc = quote_plus(query)
            fallback_map = {
                "bikeinn": f"https://www.tradeinn.com/bikeinn/en/search?q={q_enc}",
                "bike24": f"https://www.bike24.com/search-result?searchTerm={q_enc}",
                "bike_discount": f"https://www.bike-discount.de/en/search?sSearch={q_enc}",
                "bike_components": f"https://www.bike-components.com/en-eu/search?keywords={q_enc}",
            }
            target = fallback_map[store_id]
            await page.goto(target, wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(2500)
            method_used = f"fallback_url:{target}"

        bot = await detect_bot_protection(page, None)
        extracted = await extract_products_and_vat(page)
        return {
            "method": method_used,
            "bot_protection": bot,
            "extracted": extracted,
            "xhr_json_hits": xhr_hits[:20],
        }
    finally:
        try:
            page.remove_listener("response", on_response)
        except Exception:
            pass


async def inspect_and_set_portugal(page: Page, store_id: str) -> dict[str, Any]:
    """Inspect country selector controls and attempt unambiguous UI selection of Portugal."""
    controls = await page.evaluate(
        """() => {
            const matches = [];
            const re = /country|ship|deliver|land|region|store|portugal|germany|deutschland|spain|locale/i;
            const els = document.querySelectorAll('a, button, select, [role="button"], [class*="country"], [class*="shipping"], [data-testid*="country"]');
            for (const el of els) {
                const text = (el.innerText || '').trim().replace(/\\s+/g, ' ');
                const aria = el.getAttribute('aria-label') || '';
                const title = el.getAttribute('title') || '';
                const cls = typeof el.className === 'string' ? el.className : '';
                const id = el.id || '';
                const blob = `${text} ${aria} ${title} ${cls} ${id}`;
                if (re.test(blob) && text.length < 100) {
                    matches.push({
                        tag: el.tagName.toLowerCase(),
                        id,
                        cls: cls.slice(0, 80),
                        aria,
                        title,
                        text,
                        href: el.getAttribute('href') || '',
                    });
                }
                if (matches.length >= 25) break;
            }
            return matches;
        }"""
    )

    actions_taken: list[str] = []
    # Store-specific / generic safe UI attempts
    if store_id == "bike24":
        # Bike24 often has a country/shipping button in header
        for sel in [
            "button[aria-label*='country' i]",
            "button[aria-label*='shipping' i]",
            "[data-testid*='country']",
            "[class*='country-selector']",
            "header button:has-text('Germany')",
            "header a:has-text('Germany')",
            "header button:has-text('Portugal')",
            "header button:has-text('DE')",
            "button:has-text('Shipping')",
        ]:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=1000):
                    await loc.click(timeout=4000)
                    actions_taken.append(f"clicked:{sel}")
                    await page.wait_for_timeout(1200)
                    break
            except Exception:
                continue

    elif store_id == "bike_discount":
        for sel in [
            "a[title*='country' i]",
            "button[title*='country' i]",
            "[class*='delivery-country']",
            "[class*='country'] button",
            "[class*='country'] a",
            "header a:has-text('Germany')",
            "header button:has-text('Germany')",
            "header a:has-text('DE')",
        ]:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=1000):
                    await loc.click(timeout=4000)
                    actions_taken.append(f"clicked:{sel}")
                    await page.wait_for_timeout(1200)
                    break
            except Exception:
                continue

    elif store_id == "bike_components":
        for sel in [
            "[data-testid='language-listbox']:visible",
            "[aria-label*='Change shop' i]:visible",
            "[data-testid*='country']:visible",
            "button:has-text('EU'):visible",
        ]:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=1000):
                    await loc.click(timeout=4000)
                    actions_taken.append(f"clicked:{sel}")
                    await page.wait_for_timeout(1200)
                    break
            except Exception:
                continue

        if actions_taken:
            try:
                listbox_items = await page.evaluate(
                    """() => Array.from(document.querySelectorAll('[role="listbox"] *, [role="option"], [role="dialog"] button, [role="dialog"] a'))
                        .map(el => (el.innerText || '').trim().replace(/\\s+/g, ' '))
                        .filter(t => t && t.length < 80)
                        .slice(0, 40)"""
                )
                controls.append({"opened_shop_selector_items": list(dict.fromkeys(listbox_items))})
            except Exception:
                pass

        if not actions_taken:
            # Inspect header & footer interactive controls to discover where country selector lives
            header_footer_btns = await page.evaluate(
                """() => Array.from(document.querySelectorAll('header button, header a, footer button, footer select'))
                    .map(el => ({
                        inFooter: !!el.closest('footer'),
                        tag: el.tagName.toLowerCase(),
                        text: (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 60),
                        aria: el.getAttribute('aria-label') || '',
                        testid: el.getAttribute('data-testid') || '',
                        href: el.getAttribute('href') || ''
                    }))
                    .filter(x => x.text || x.aria || x.testid)
                    .slice(0, 40)"""
            )
            controls.append({"header_footer_debug": header_footer_btns})

    elif store_id == "bikeinn":
        for sel in [
            "#paisos_mobile_tienda:visible",
            "#pais_seleccionado:visible",
            "[id*='pais']:visible",
            "[id*='country']:visible",
            "[class*='country']:visible",
            "a:has-text('Shipping to:'):visible",
        ]:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=1000):
                    await loc.click(timeout=4000)
                    actions_taken.append(f"clicked:{sel}")
                    await page.wait_for_timeout(1200)
                    break
            except Exception:
                continue

    # If a modal/select opened, try selecting Portugal
    if actions_taken:
        # Check <select> elements first
        try:
            selects = page.locator("select")
            count = await selects.count()
            for idx in range(min(count, 8)):
                sel_loc = selects.nth(idx)
                if await sel_loc.is_visible(timeout=500):
                    opts = await sel_loc.locator("option").all_inner_texts()
                    pt_opt = next((o for o in opts if "portugal" in o.lower()), None)
                    if pt_opt:
                        await sel_loc.select_option(label=pt_opt.strip(), timeout=4000)
                        actions_taken.append(f"selected_option:{pt_opt.strip()}")
                        await page.wait_for_timeout(1500)
                        break
        except Exception:
            pass

        # Try clicking a Portugal option in a modal/list
        for pt_sel in [
            "[role='option']:has-text('Portugal')",
            "[role='listbox'] button:has-text('Portugal')",
            "[role='listbox'] a:has-text('Portugal')",
            "[role='dialog'] a:has-text('Portugal')",
            "[role='dialog'] button:has-text('Portugal')",
            "li:has-text('Portugal')",
            "button:has-text('Portugal')",
            "a:has-text('Portugal')",
        ]:
            try:
                loc = page.locator(pt_sel).first
                if await loc.is_visible(timeout=800):
                    await loc.click(timeout=4000)
                    actions_taken.append(f"clicked_pt:{pt_sel}")
                    await page.wait_for_timeout(1500)
                    break
            except Exception:
                continue

        # Look for a Save / Confirm / Apply button
        for save_sel in [
            "[role='dialog'] button:has-text('Save')",
            "[role='dialog'] button:has-text('Confirm')",
            "[role='dialog'] button:has-text('Apply')",
            "button:has-text('Save')",
            "button:has-text('Confirm')",
            "button:has-text('Apply')",
        ]:
            try:
                loc = page.locator(save_sel).first
                if await loc.is_visible(timeout=800):
                    await loc.click(timeout=4000)
                    actions_taken.append(f"clicked_save:{save_sel}")
                    await page.wait_for_timeout(2000)
                    break
            except Exception:
                continue

    return {"candidate_controls": controls, "actions_taken": actions_taken}


async def check_shipping_page(page: Page, base_url: str) -> dict[str, Any]:
    """Find a shipping-costs link on the page and extract Portugal shipping info."""
    try:
        shipping_href = await page.evaluate(
            """() => {
                const links = Array.from(document.querySelectorAll('a[href]'));
                for (const a of links) {
                    const txt = (a.innerText || '').toLowerCase();
                    const href = a.getAttribute('href') || '';
                    if (!href || href === '#' || href.startsWith('javascript:')) continue;
                    if (/shipping|delivery|versand/.test(txt) || /shipping|delivery|versand|envio/.test(href.toLowerCase())) {
                        return a.href;
                    }
                }
                return null;
            }"""
        )
        if not shipping_href:
            return {"found": False}

        target = urljoin(base_url, shipping_href)
        resp = await page.goto(target, wait_until="domcontentloaded", timeout=20000)
        await page.wait_for_timeout(1200)
        status = resp.status if resp else None
        bot = await detect_bot_protection(page, status)
        if bot["blocked"]:
            return {"found": True, "url": target, "bot_protection": bot}

        pt_lines = await page.evaluate(
            """() => {
                const text = (document.body && document.body.innerText) || '';
                const lines = text.split('\\n').map(l => l.trim()).filter(Boolean);
                const out = [];
                for (let i = 0; i < lines.length; i++) {
                    if (/portugal/i.test(lines[i])) {
                        out.push(lines.slice(Math.max(0, i - 1), Math.min(lines.length, i + 4)).join(' | '));
                    }
                    if (out.length >= 5) break;
                }
                return out;
            }"""
        )
        return {"found": True, "url": page.url, "http_status": status, "portugal_mentions": pt_lines}
    except Exception as exc:
        return {"found": False, "error": str(exc)}


async def probe_store(
    store_id: str,
    meta: dict[str, str],
    query: str,
    headed: bool,
    channel: str | None,
    fresh: bool,
) -> dict[str, Any]:
    profile_dir = PROFILE_BASE / store_id
    if fresh and profile_dir.exists():
        shutil.rmtree(profile_dir)
    profile_dir.mkdir(parents=True, exist_ok=True)

    result: dict[str, Any] = {
        "store_id": store_id,
        "name": meta["name"],
        "start_url": meta["url"],
    }

    async with async_playwright() as pw:
        launch_kwargs: dict[str, Any] = {
            "user_data_dir": str(profile_dir),
            "headless": not headed,
            "locale": "en-GB",
            "viewport": {"width": 1440, "height": 900},
        }
        if channel:
            launch_kwargs["channel"] = channel

        context = await pw.chromium.launch_persistent_context(**launch_kwargs)
        page = context.pages[0] if context.pages else await context.new_page()

        try:
            resp = await page.goto(meta["url"], wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(2000)
            status = resp.status if resp else None
            bot = await detect_bot_protection(page, status)

            result["initial_landing"] = {
                "http_status": status,
                "final_url": page.url,
                "title": bot["title"],
                "bot_protection": bot,
            }

            if bot["blocked"]:
                result["status"] = "BOT_BLOCKED"
                return result

            # Step 2: Cookie banner
            print(f"  [{store_id}] cookie banner...", flush=True)
            result["cookie_banner"] = await handle_cookie_banner(page)

            # Re-check bot protection in case banner transition triggered challenge
            bot_post_cookie = await detect_bot_protection(page, None)
            if bot_post_cookie["blocked"]:
                result["status"] = "BOT_BLOCKED_AFTER_COOKIE"
                result["bot_protection_post_cookie"] = bot_post_cookie
                return result

            # Step 3: Initial locale / country / VAT state
            print(f"  [{store_id}] initial locale...", flush=True)
            result["initial_locale_state"] = await capture_locale_state(page)

            # Step 4: Before-PT Search Probe
            print(f"  [{store_id}] search probe...", flush=True)
            search_before = await run_search_probe(page, store_id, query)
            result["search_before_pt"] = search_before

            first_product_url: str | None = None
            prods = (search_before.get("extracted") or {}).get("products") or []
            if prods:
                first_product_url = prods[0].get("url")

            if first_product_url:
                print(f"  [{store_id}] product before PT: {first_product_url}", flush=True)
                result["product_before_pt"] = await extract_single_product_info(page, first_product_url)
            else:
                result["product_before_pt"] = None

            if (search_before.get("bot_protection") or {}).get("blocked"):
                result["status"] = "BOT_BLOCKED_ON_SEARCH"
                return result

            # Return to landing or stay on page to inspect country selector
            await page.goto(result["initial_landing"]["final_url"], wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(1500)

            # Step 5: Portugal Localization Probe
            print(f"  [{store_id}] Portugal localization probe...", flush=True)
            pt_probe = await inspect_and_set_portugal(page, store_id)
            result["portugal_localization_probe"] = pt_probe
            result["after_pt_locale_state"] = await capture_locale_state(page)

            # Step 6: After-PT Price & VAT Check (if actions were taken or URL changed)
            if pt_probe.get("actions_taken"):
                print(f"  [{store_id}] after PT check...", flush=True)
                if first_product_url:
                    result["product_after_pt"] = await extract_single_product_info(page, first_product_url)
                else:
                    result["search_after_pt"] = await run_search_probe(page, store_id, query)
            else:
                result["product_after_pt"] = None

            # Step 7: Shipping Info Check
            print(f"  [{store_id}] shipping page check...", flush=True)
            await page.goto(result["initial_landing"]["final_url"], wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(1000)
            result["shipping_page_check"] = await check_shipping_page(page, result["initial_landing"]["final_url"])
            result["status"] = "OK"

        except Exception as exc:
            result["status"] = "ERROR"
            result["error"] = str(exc)
        finally:
            await context.close()

    return result


def print_summary(report: dict[str, Any]) -> None:
    print("\n" + "=" * 72)
    print("PHASE 1 PLAYWRIGHT SPIKE SUMMARY")
    print("=" * 72)
    for store_id, data in report["stores"].items():
        landing = data.get("initial_landing") or {}
        bot = landing.get("bot_protection") or {}
        print(f"\n[{store_id}] {data.get('name')} -> status={data.get('status')}")
        print(f"  Landing: HTTP {landing.get('http_status')} | {landing.get('final_url')}")
        print(f"  Title:   {landing.get('title')}")
        if bot.get("blocked"):
            print(f"  BLOCKED: {bot.get('hard_block_signals')}")
            continue
        cmp_info = data.get("cookie_banner") or {}
        print(f"  CMP:     detected={cmp_info.get('detected_cmp')} clicked={cmp_info.get('clicked_selector')}")
        loc0 = data.get("initial_locale_state") or {}
        print(f"  Init cookies ({len(loc0.get('relevant_cookies', []))}): {[c['name'] + '=' + c['value'] for c in loc0.get('relevant_cookies', [])[:6]]}")
        sb = (data.get("search_before_pt") or {}).get("extracted") or {}
        prods = sb.get("products") or []
        print(f"  Search products found: {len(prods)} | XHR hits: {len((data.get('search_before_pt') or {}).get('xhr_json_hits', []))}")
        if prods:
            print(f"    #1: {prods[0].get('title')} | {prods[0].get('price_text')}")
        pb = data.get("product_before_pt") or {}
        pa = data.get("product_after_pt") or {}
        if pb:
            print(f"  Prod BEFORE PT: prices={pb.get('first_prices', [])[:3]} | vat={pb.get('vat_lines', [])[:2]}")
        pt_probe = data.get("portugal_localization_probe") or {}
        print(f"  PT actions: {pt_probe.get('actions_taken')}")
        if pa:
            print(f"  Prod AFTER PT:  prices={pa.get('first_prices', [])[:3]} | vat={pa.get('vat_lines', [])[:2]}")
        ship = data.get("shipping_page_check") or {}
        print(f"  Shipping check: {ship.get('url')} | mentions={len(ship.get('portugal_mentions', []))}")
    print("\nFull JSON report written to:", REPORT_PATH)


async def async_main(args: argparse.Namespace) -> int:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing_stores: dict[str, Any] = {}
    if REPORT_PATH.exists():
        try:
            existing_stores = json.loads(REPORT_PATH.read_text()).get("stores") or {}
        except Exception:
            existing_stores = {}

    report: dict[str, Any] = {
        "query": args.query,
        "headed": args.headed,
        "channel": args.channel,
        "stores": existing_stores,
    }
    for sid in args.stores:
        if sid not in STORES:
            print(f"Unknown store id: {sid}", file=sys.stderr)
            return 1
        print(f"Probing {sid} ({STORES[sid]['url']})...", flush=True)
        store_res = await probe_store(
            store_id=sid,
            meta=STORES[sid],
            query=args.query,
            headed=args.headed,
            channel=args.channel,
            fresh=args.fresh,
        )
        store_res["channel_tested"] = args.channel
        report["stores"][sid] = store_res
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print_summary(report)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Playwright Phase 1 spike for EU bike stores.")
    parser.add_argument(
        "--stores",
        nargs="+",
        default=list(STORES.keys()),
        help="Store IDs to probe (default: all 4)",
    )
    parser.add_argument(
        "--query",
        default="Shimano CN-HG701",
        help="Part query for search probe",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Run browser in headed mode",
    )
    parser.add_argument(
        "--channel",
        default=None,
        help="Optional Playwright browser channel (e.g., chrome)",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Clear persistent spike profiles before running",
    )
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(async_main(parse_args())))
