(() => {
  const PRICE_RE = /(?:€\s*)?(\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2}))(?:\s*€)?/;
  const FULL_EUR_RE = /(?:€\s*\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})|\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})\s*€)/;

  function parseEurPrice(raw) {
    if (typeof raw === "number") {
      return Number.isFinite(raw) && raw >= 0 ? Math.round(raw * 100) / 100 : null;
    }
    if (!raw) return null;
    const m = String(raw).match(PRICE_RE);
    if (!m) return null;
    let num = m[1];
    if (num.includes(",") && num.includes(".")) {
      if (num.lastIndexOf(",") > num.lastIndexOf(".")) {
        num = num.replace(/\./g, "").replace(",", ".");
      } else {
        num = num.replace(/,/g, "");
      }
    } else if (num.includes(",")) {
      num = num.replace(",", ".");
    }
    const parsed = Number.parseFloat(num);
    return Number.isFinite(parsed) && parsed >= 0 ? Math.round(parsed * 100) / 100 : null;
  }

  function detectStoreId(hostname) {
    const h = (hostname || "").toLowerCase();
    if (h.includes("bike24.")) return "bike24";
    if (h.includes("bike-discount.")) return "bike_discount";
    if (h.includes("bike-components.")) return "bike_components";
    if (h.includes("tradeinn.com")) return "bikeinn";
    return null;
  }

  function findProductNode(obj) {
    if (!obj) return null;
    if (Array.isArray(obj)) {
      for (const item of obj) {
        const hit = findProductNode(item);
        if (hit) return hit;
      }
      return null;
    }
    if (typeof obj !== "object") return null;
    const typ = obj["@type"];
    const types = Array.isArray(typ) ? typ : [typ];
    if (types.includes("Product") || types.includes("ProductGroup")) {
      return obj;
    }
    if (obj.mainEntity) {
      const hit = findProductNode(obj.mainEntity);
      if (hit) return hit;
    }
    if (obj["@graph"]) {
      const hit = findProductNode(obj["@graph"]);
      if (hit) return hit;
    }
    return null;
  }

  function extractJsonLdProduct() {
    const scripts = document.querySelectorAll('script[type="application/ld+json"]');
    for (const s of scripts) {
      try {
        const parsed = JSON.parse(s.textContent || "");
        const node = findProductNode(parsed);
        if (node) return node;
      } catch {
        // ignore invalid JSON-LD blocks
      }
    }
    return null;
  }

  function parseAvailability(avail) {
    if (!avail) return { in_stock: null, stock_text: null };
    const low = String(avail).toLowerCase();
    if (low.includes("instock") || low.includes("limitedavailability") || low.includes("onlineonly")) {
      return { in_stock: true, stock_text: "In stock" };
    }
    if (low.includes("outofstock") || low.includes("soldout") || low.includes("discontinued")) {
      return { in_stock: false, stock_text: "Out of stock" };
    }
    if (low.includes("preorder") || low.includes("backorder")) {
      return { in_stock: false, stock_text: "Backorder / Preorder" };
    }
    return { in_stock: null, stock_text: null };
  }

  function extractImage(img) {
    if (typeof img === "string") return img;
    if (Array.isArray(img) && img.length) return extractImage(img[0]);
    if (img && typeof img === "object") return img.url || img.contentUrl || null;
    return null;
  }

  function parseStockFromText(text) {
    if (!text) return { in_stock: null, stock_text: null };
    const lines = String(text)
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean);
    const hit = lines.find((l) =>
      /in stock|out of stock|not available|available|ready for|delivery in|dispatch|sold out/i.test(l) &&
      l.length < 90
    );
    if (!hit) return { in_stock: null, stock_text: null };
    const low = hit.toLowerCase();
    if (low.includes("out of stock") || low.includes("not available") || low.includes("sold out")) {
      return { in_stock: false, stock_text: hit };
    }
    if (low.includes("in stock") || low.includes("available") || low.includes("ready for")) {
      return { in_stock: true, stock_text: hit };
    }
    return { in_stock: null, stock_text: hit };
  }

  function detectQuery(storeId) {
    const params = new URLSearchParams(location.search);
    const fromParam =
      params.get("search") ||
      params.get("query") ||
      params.get("searchTerm") ||
      params.get("sSearch") ||
      params.get("filters[term]") ||
      params.get("q") ||
      params.get("keywords") ||
      params.get("term") ||
      "";
    if (fromParam.trim()) return fromParam.trim();

    const selectors = [
      "#buscador_google",
      "[data-testid='search-flyout-input']",
      "input[name='search']",
      "input[name='searchTerm']",
      "input[name='sSearch']",
      "input[type='search']",
      "input[placeholder*='Search' i]",
      "input[placeholder*='Find' i]",
    ];
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el && el.value && el.value.trim()) {
        return el.value.trim();
      }
    }
    if (storeId === "bike24" && /search/i.test(location.pathname)) {
      const h1 = document.querySelector("h1")?.innerText || "";
      const m = h1.match(/["“](.+?)["”]/);
      if (m) return m[1];
    }
    return "";
  }

  function detectPortugal(storeId) {
    if (storeId === "bikeinn") {
      const flag = document.querySelector("#js-bandera_pais")?.getAttribute("src") || "";
      if (flag.includes("/159.png")) return true;
    }
    const headerText = document.querySelector("header")?.innerText || "";
    const footerText = document.querySelector("footer")?.innerText || "";
    if (/portugal/i.test(headerText) || /portugal/i.test(footerText)) return true;
    const titleEls = document.querySelectorAll("[aria-label*='Portugal' i], [title*='Portugal' i]");
    return titleEls.length > 0;
  }

  function extractSearchCards(storeId) {
    const selectorMap = {
      bike24: [
        "[data-testid*='product']",
        "[class*='product-tile']",
        "[class*='product-card']",
        "article",
        "li[class*='product']",
      ],
      bike_discount: [
        ".card.product-box",
        ".product-box",
        ".cms-listing-col",
        ".product--box",
        "[class*='product-item']",
        "[data-testid*='product']",
        "article",
      ],
      bike_components: ["[data-testid*='product']", "article"],
      bikeinn: ["li[class*='product']", "[class*='product-card']", "article"],
    };

    const candidates = selectorMap[storeId] || ["article"];
    const results = [];
    const seenUrls = new Set();

    const NON_SELLING_CLASS_RE =
      /^(?:list-price.*|.*(?:pseudo|rrp|uvp|old[-_]?price|strike|crossed|reference[-_]?price|unit[-_]?price|price[-_]?unit).*)$/i;
    const RRP_OR_UNIT_LINE_RE =
      /\b(?:rrp|uvp|list\s*price|instead\s*of|was)\b|\/\s*(?:l|kg|g|ml|m|100\s*[gml])\b/i;
    const INLINE_RRP_RE =
      /(?:rrp|uvp|list\s*price|instead\s*of|was)\*?\s*:?\s*(?:€\s*\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})|\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})\s*€)/gi;
    const INLINE_UNIT_RE =
      /(?:€\s*\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})|\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})\s*€)\s*\/\s*(?:l|kg|g|ml|m|100\s*[gml])\b/gi;
    const FROM_RE = /\b(?:from|ab)\b/i;
    const FULL_EUR_GLOBAL_RE =
      /(?:€\s*\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})|\d{1,4}(?:[.,]\d{3})*(?:[.,]\d{2})\s*€)/g;

    function cleanText(s) {
      return String(s || "").replace(/\u00a0/g, " ").trim();
    }

    function normalizeSpaces(s) {
      return String(s || "").replace(/[\u00a0\s]+/g, " ").trim();
    }

    function isNonSellingEl(el) {
      if (!el || el.nodeType !== 1) return false;
      const tag = (el.tagName || "").toLowerCase();
      if (tag === "s" || tag === "del" || tag === "strike") return true;
      if (el.classList) {
        for (const cls of el.classList) {
          // Preserve Shopware's wrapper class `with-list-price`
          if (NON_SELLING_CLASS_RE.test(cls)) return true;
        }
      }
      return false;
    }

    function stripNonSellingNodes(clone) {
      if (!clone || clone.nodeType !== 1) return;
      const toRemove = [];
      for (const el of clone.querySelectorAll("*")) {
        if (isNonSellingEl(el)) {
          toRemove.push(el);
          continue;
        }
        const txt = normalizeSpaces(el.textContent || "");
        if (
          txt.length > 0 &&
          txt.length < 100 &&
          el.children.length <= 2 &&
          /^(?:rrp|uvp|list\s*price|instead\s*of|was)\b/i.test(txt)
        ) {
          const matches = txt.match(FULL_EUR_GLOBAL_RE) || [];
          if (matches.length <= 1) {
            toRemove.push(el);
          }
        }
      }
      for (const el of toRemove) {
        el.remove();
      }
    }

    function extractPriceTextNoRrp(rawText) {
      const cleaned = normalizeSpaces(
        String(rawText || "")
          .replace(/\u00a0/g, " ")
          .replace(INLINE_RRP_RE, " ")
          .replace(INLINE_UNIT_RE, " ")
      );
      const m = cleaned.match(FULL_EUR_RE);
      return m ? m[0] : null;
    }

    function pickSellingPrice(node) {
      const prioritySelectors = [
        ".product-detail-price",
        ".product-price",
        ".price--default",
        ".price--discount",
        "[itemprop='price']",
        "[data-testid*='price' i]",
      ];
      for (const sel of prioritySelectors) {
        for (const el of node.querySelectorAll(sel)) {
          if (isNonSellingEl(el) || el.closest("s, del, strike")) continue;
          const clone = el.cloneNode(true);
          stripNonSellingNodes(clone);
          const raw = normalizeSpaces(clone.textContent || "");
          const pText = extractPriceTextNoRrp(raw);
          const priceEur = pText ? parseEurPrice(pText) : null;
          if (priceEur !== null) {
            const origText = normalizeSpaces(el.textContent || "");
            return {
              priceEur,
              isFrom: FROM_RE.test(raw) || FROM_RE.test(origText),
            };
          }
        }
      }

      const liveLines = cleanText(node.innerText || "")
        .split("\n")
        .map((l) => l.trim())
        .filter(Boolean);
      const sellingLines = liveLines.filter(
        (l) => FULL_EUR_RE.test(l) && !RRP_OR_UNIT_LINE_RE.test(l)
      );
      const fromLine = sellingLines.find((l) => FROM_RE.test(l));
      if (fromLine) {
        const m = fromLine.match(FULL_EUR_RE);
        const p = m ? parseEurPrice(m[0]) : null;
        if (p !== null) return { priceEur: p, isFrom: true };
      }
      if (sellingLines.length > 0) {
        const m = sellingLines[0].match(FULL_EUR_RE);
        const p = m ? parseEurPrice(m[0]) : null;
        if (p !== null) return { priceEur: p, isFrom: FROM_RE.test(sellingLines[0]) };
      }

      const rootClone = node.cloneNode(true);
      stripNonSellingNodes(rootClone);
      const cloneText = normalizeSpaces(rootClone.textContent || "");
      const cloneMatch = extractPriceTextNoRrp(cloneText);
      const clonePrice = cloneMatch ? parseEurPrice(cloneMatch) : null;
      if (clonePrice !== null) {
        return { priceEur: clonePrice, isFrom: FROM_RE.test(cloneText) };
      }
      return { priceEur: null, isFrom: false };
    }

    function pushCard(node, linkEl) {
      const href = linkEl?.href || "";
      if (!href || seenUrls.has(href)) return;
      const text = cleanText(node.innerText || "");
      const { priceEur, isFrom } = pickSellingPrice(node);
      if (priceEur === null) return;

      const lines = text
        .split("\n")
        .map((l) => cleanText(l))
        .filter(Boolean);
      const linkText = cleanText(linkEl?.innerText || "");
      const title =
        (linkText.length > 6 && !/€/.test(linkText) ? linkText : "") ||
        lines.find(
          (l) =>
            l.length > 6 &&
            !/€|rrp|uvp|reduced price|best price|new in|rated|save\s+\d|^\d+\s*%$/i.test(l)
        ) ||
        lines[0] ||
        "";
      if (!title) return;

      seenUrls.add(href);
      const stockInfo = parseStockFromText(text);
      const img =
        node.querySelector("img")?.currentSrc ||
        node.querySelector("img")?.getAttribute("src") ||
        node.querySelector("img")?.getAttribute("data-src") ||
        null;
      results.push({
        store_id: storeId,
        title: title.slice(0, 200),
        price_eur: priceEur,
        in_stock: stockInfo.in_stock,
        stock_text: stockInfo.stock_text,
        product_url: href,
        image_url: img && !img.startsWith("data:image/") ? img : null,
        variant_label: isFrom ? "From (multiple options)" : null,
        mpn: null,
        vat_included_pt: true,
      });
    }

    for (const sel of candidates) {
      const nodes = document.querySelectorAll(sel);
      for (const node of nodes) {
        const link =
          (node.matches("a[href]") ? node : null) ||
          node.querySelector("a.product-name") ||
          node.querySelector("a.product--title") ||
          node.querySelector("a[href*='/p']") ||
          node.querySelector("a[href]") ||
          node.closest("a[href]");
        pushCard(node, link);
        if (results.length >= 25) break;
      }
      if (results.length >= 3) break;
    }

    // Fallback: scan product anchors directly if container selectors missed
    if (results.length === 0) {
      const linkSelector =
        storeId === "bike24"
          ? "a[href*='/p'][href*='.html'], a[href*='/p']"
          : storeId === "bike_components"
            ? "a[href*='/p/']"
            : storeId === "bikeinn"
              ? "a[href*='/p']"
              : "a[href*='/en/']";
      for (const a of document.querySelectorAll(linkSelector)) {
        if (storeId === "bikeinn" && !/\/\d{5,}\/p/.test(a.href)) continue;
        let container = a;
        if (storeId === "bike24") {
          for (let depth = 0; depth < 6 && container; depth++) {
            const pCount = container.querySelectorAll("a[href*='/p'][href*='.html']").length;
            if (pCount > 1) {
              container = null;
              break;
            }
            if (FULL_EUR_RE.test(cleanText(container.innerText || ""))) break;
            container = container.parentElement;
          }
        } else {
          container = a.closest("article, li, div") || a.parentElement;
        }
        if (container) {
          pushCard(container, a);
        }
        if (results.length >= 25) break;
      }
    }

    return results;
  }

  function extractSingleProduct(storeId) {
    const ld = extractJsonLdProduct();
    const h1 = document.querySelector("h1")?.innerText?.trim() || "";
    const ogImg = document.querySelector('meta[property="og:image"]')?.getAttribute("content") || null;
    const bodyText = document.body?.innerText || "";
    const domStock = parseStockFromText(bodyText);

    let title = h1;
    let priceEur = null;
    let inStock = domStock.in_stock;
    let stockText = domStock.stock_text;
    let imageUrl = ogImg;
    let mpn = null;
    let variantLabel = null;
    const variants = [];

    if (ld) {
      title = String(ld.name || title || "").trim();
      imageUrl = extractImage(ld.image) || imageUrl;
      mpn = ld.mpn ? String(ld.mpn) : ld.sku ? String(ld.sku) : null;

      if (Array.isArray(ld.hasVariant) && ld.hasVariant.length > 0) {
        for (const v of ld.hasVariant) {
          const offersRaw = v?.offers;
          const off = Array.isArray(offersRaw) ? offersRaw[0] : offersRaw || {};
          const vPrice = parseEurPrice(off?.price);
          const avail = parseAvailability(off?.availability);
          const vMpn = v?.mpn || v?.sku || null;
          const vLabel = String(v?.size || v?.color || vMpn || v?.name || "Variant").trim();
          variants.push({
            label: vLabel,
            price_eur: vPrice,
            in_stock: avail.in_stock,
            stock_text: avail.stock_text,
            url: off?.url || v?.url || location.href,
            mpn: vMpn ? String(vMpn) : null,
          });
        }
        const matched = variants.find((v) => v.url === location.href) || variants[0];
        if (matched) {
          priceEur = matched.price_eur;
          inStock = matched.in_stock ?? inStock;
          stockText = stockText || matched.stock_text;
          variantLabel = matched.label;
          mpn = matched.mpn || mpn;
        }
      } else if (ld.offers) {
        const offersList = Array.isArray(ld.offers) ? ld.offers : [ld.offers];
        for (const off of offersList) {
          if (!off || typeof off !== "object") continue;
          const oPrice = parseEurPrice(off.lowPrice ?? off.price);
          const avail = parseAvailability(off.availability);
          const parts = [off.size, off.color, off.name].filter(Boolean).map((x) => String(x).trim());
          const oLabel = parts.join(" / ") || null;
          if (oLabel || oPrice !== null) {
            variants.push({
              label: oLabel || "Default",
              price_eur: oPrice,
              in_stock: avail.in_stock,
              stock_text: avail.stock_text,
              url: off.url || location.href,
              mpn: off.sku ? String(off.sku) : mpn,
            });
          }
        }
        if (variants.length > 0) {
          priceEur = variants[0].price_eur;
          inStock = variants[0].in_stock ?? inStock;
          stockText = stockText || variants[0].stock_text;
          if (variants[0].label !== "Default") {
            variantLabel = variants[0].label;
          }
        }
      }
    }

    if (priceEur === null) {
      const priceSelectors = [
        "[itemprop='price']",
        "[data-testid*='price']",
        ".price--content",
        ".product--price",
        "#precio_producto",
        "[class*='price']",
      ];
      for (const sel of priceSelectors) {
        const el = document.querySelector(sel);
        const contentVal = el?.getAttribute("content") || el?.innerText || "";
        const parsed = parseEurPrice(contentVal);
        if (parsed !== null && parsed > 0) {
          priceEur = parsed;
          break;
        }
      }
    }

    if (!title && priceEur === null) return null;
    return {
      store_id: storeId,
      product_url: location.href,
      title: title || "Bike Product",
      price_eur: priceEur,
      in_stock: inStock,
      stock_text: stockText,
      image_url: imageUrl,
      mpn,
      variant_label: variantLabel,
      variants,
      vat_included_pt: true,
    };
  }

  const storeId = detectStoreId(location.hostname);
  if (!storeId) {
    return {
      store_id: null,
      page_type: "unsupported",
      url: location.href,
      query: "",
      pt_detected: false,
      results: [],
      product: null,
    };
  }

  const query = detectQuery(storeId);
  const ptDetected = detectPortugal(storeId);
  const isSearchUrl =
    /search|buscador|s\?|[?&]query=/i.test(location.pathname + location.search) ||
    Boolean(query && !/\/\d{5,}\/p|\/p\d+\.html|\/p\//.test(location.pathname));

  const searchResults = extractSearchCards(storeId);
  const product = extractSingleProduct(storeId);

  let pageType = "unknown";
  if (!isSearchUrl && product && product.price_eur !== null) {
    pageType = "product";
  } else if (searchResults.length > 0) {
    pageType = "search";
  } else if (product && product.price_eur !== null) {
    pageType = "product";
  }

  return {
    store_id: storeId,
    page_type: pageType,
    url: location.href,
    query,
    pt_detected: ptDetected,
    results: searchResults,
    product,
  };
})();
