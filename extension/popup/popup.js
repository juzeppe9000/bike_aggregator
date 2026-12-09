const STORE_NAMES = {
  bike24: "Bike24",
  bike_discount: "Bike-Discount",
  bike_components: "Bike-Components",
  bikeinn: "Bikeinn (Tradeinn)",
};

let extractedData = null;
let cartsCache = [];

function $(id) {
  return document.getElementById(id);
}

function formatEur(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  return `€${Number(val).toFixed(2)}`;
}

function showBanner(msg, isError = false) {
  const el = $("status-banner");
  el.textContent = msg;
  el.className = `banner ${isError ? "banner-err" : "banner-ok"}`;
}

function getBackendUrl() {
  return ($("backend-url").value || "http://127.0.0.1:8080").trim().replace(/\/+$/, "");
}

async function saveBackendUrl(url) {
  $("backend-url").value = url;
  await chrome.storage.local.set({ backendUrl: url });
}

async function checkBackendHealth() {
  const badge = $("backend-badge");
  const base = getBackendUrl();
  try {
    const res = await fetch(`${base}/api/health`);
    if (res.ok) {
      badge.textContent = "API Connected";
      badge.className = "badge badge-emerald";
      return true;
    }
  } catch {
    // connection failed
  }
  badge.textContent = "API Offline";
  badge.className = "badge badge-rose";
  return false;
}

async function loadCartsIntoSelect() {
  const base = getBackendUrl();
  const cartSelect = $("cart-select");
  cartSelect.innerHTML = "";
  try {
    const res = await fetch(`${base}/api/carts`);
    if (!res.ok) return;
    const summaries = await res.json();
    cartsCache = [];
    for (const s of summaries) {
      const detailRes = await fetch(`${base}/api/carts/${s.id}`);
      if (detailRes.ok) {
        cartsCache.push(await detailRes.json());
      }
    }
  } catch {
    cartsCache = [];
  }

  if (cartsCache.length === 0) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "No carts found — create one in the web app";
    cartSelect.appendChild(opt);
    $("pin-product-btn").disabled = true;
    populateSlotsSelect();
    return;
  }

  for (const cart of cartsCache) {
    const opt = document.createElement("option");
    opt.value = String(cart.id);
    opt.textContent = `${cart.name} (${cart.slots.length} slots)`;
    cartSelect.appendChild(opt);
  }
  $("pin-product-btn").disabled = false;
  populateSlotsSelect();
}

function populateSlotsSelect() {
  const cartId = Number($("cart-select").value);
  const slotSelect = $("slot-select");
  slotSelect.innerHTML = "";

  const newOpt = document.createElement("option");
  newOpt.value = "__new__";
  newOpt.textContent = "+ Create new slot";
  slotSelect.appendChild(newOpt);

  const cart = cartsCache.find((c) => c.id === cartId);
  if (cart) {
    for (const slot of cart.slots) {
      const opt = document.createElement("option");
      opt.value = String(slot.id);
      opt.textContent = `${slot.label} (x${slot.quantity})`;
      slotSelect.appendChild(opt);
    }
  }
  toggleNewSlotFields();
}

function toggleNewSlotFields() {
  const isNew = $("slot-select").value === "__new__";
  $("new-slot-fields").classList.toggle("hidden", !isNew);
}

function renderExtractedData(data) {
  extractedData = data;
  const storeName = data.store_id ? STORE_NAMES[data.store_id] || data.store_id : "Unsupported Site";
  $("store-name").textContent = storeName;

  const ptBadge = $("pt-badge");
  if (!data.store_id) {
    ptBadge.textContent = "Unsupported";
    ptBadge.className = "badge badge-muted";
    $("tab-hint").textContent =
      "Open a search or product page on Bike24, Bike-Discount, Bike-Components, or Bikeinn.";
    return;
  }

  if (data.pt_detected) {
    ptBadge.textContent = "PT Detected";
    ptBadge.className = "badge badge-emerald";
  } else {
    ptBadge.textContent = "Check PT Country";
    ptBadge.className = "badge badge-amber";
  }

  if (data.results && data.results.length > 0) {
    $("search-section").classList.remove("hidden");
    $("search-count").textContent = `${data.results.length} results extracted`;
    $("search-query-input").value = data.query || "";
    $("send-search-btn").textContent = `Send ${data.results.length} Results to App`;

    const list = $("results-preview");
    list.innerHTML = "";
    for (const item of data.results.slice(0, 12)) {
      const li = document.createElement("li");
      const titleSpan = document.createElement("span");
      titleSpan.className = "preview-title";
      titleSpan.textContent = item.title;
      const priceSpan = document.createElement("span");
      priceSpan.className = "preview-price";
      priceSpan.textContent = formatEur(item.price_eur);
      li.appendChild(titleSpan);
      li.appendChild(priceSpan);
      list.appendChild(li);
    }
  }

  if (data.product) {
    const p = data.product;
    $("product-section").classList.remove("hidden");
    $("prod-title").textContent = p.title;
    $("prod-price").textContent = formatEur(p.price_eur);
    $("prod-stock").textContent =
      p.stock_text || (p.in_stock === false ? "Out of stock" : "In stock / Unknown");
    $("prod-mpn").textContent = p.mpn ? `MPN: ${p.mpn}` : "";
    $("new-slot-label").value = p.title.slice(0, 60);

    if (p.variants && p.variants.length > 1) {
      $("variant-wrap").classList.remove("hidden");
      const vs = $("variant-select");
      vs.innerHTML = "";
      p.variants.forEach((v, idx) => {
        const opt = document.createElement("option");
        opt.value = String(idx);
        opt.textContent = `${v.label}${v.mpn ? ` (${v.mpn})` : ""} — ${formatEur(v.price_eur)}`;
        vs.appendChild(opt);
      });
    }
  }

  if ((!data.results || data.results.length === 0) && !data.product) {
    $("tab-hint").textContent =
      "No products detected on this page yet. Wait for search results to load, then reopen this popup.";
  } else {
    $("tab-hint").textContent = "Ready to send directly into your local Portugal comparator.";
  }
}

async function sendSearchResults(resultsToSend, queryOverride) {
  if (!extractedData || !extractedData.store_id) return;
  const query = (queryOverride || $("search-query-input").value || extractedData.query || "").trim();
  if (!query) {
    showBanner("Enter the search query string so the app matches it.", true);
    return;
  }

  const base = getBackendUrl();
  const res = await fetch(`${base}/api/ingest/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      store_id: extractedData.store_id,
      query,
      results: resultsToSend,
      pt_confirmed: Boolean(extractedData.pt_detected),
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    showBanner(err.detail || `Failed: HTTP ${res.status}`, true);
    return;
  }
  const body = await res.json();
  showBanner(`Saved ${body.saved_count} item(s) for "${body.query_norm}". Return to the app tab!`);
}

async function pinProductToCart() {
  if (!extractedData || !extractedData.product) return;
  const cartId = Number($("cart-select").value);
  if (!cartId) {
    showBanner("Select or create a cart first.", true);
    return;
  }

  const p = { ...extractedData.product };
  if (p.variants && p.variants.length > 1 && !$("variant-wrap").classList.contains("hidden")) {
    const chosen = p.variants[Number($("variant-select").value)];
    if (chosen) {
      p.variant_label = chosen.label;
      if (chosen.price_eur !== null) p.price_eur = chosen.price_eur;
      if (chosen.mpn) p.mpn = chosen.mpn;
      if (chosen.url) p.product_url = chosen.url;
      if (chosen.in_stock !== null) p.in_stock = chosen.in_stock;
    }
  }

  const slotVal = $("slot-select").value;
  const isNew = slotVal === "__new__";
  const base = getBackendUrl();
  const res = await fetch(`${base}/api/ingest/product`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      store_id: extractedData.store_id,
      cart_id: cartId,
      slot_id: isNew ? null : Number(slotVal),
      new_slot_label: isNew ? $("new-slot-label").value.trim() || p.title : null,
      quantity: isNew ? Math.max(1, Number($("new-slot-qty").value) || 1) : 1,
      is_bulky: false,
      offer: {
        status: "pinned",
        product_url: p.product_url,
        product_title: p.title,
        variant_label: p.variant_label,
        mpn: p.mpn,
        unit_price_eur: p.price_eur,
        in_stock: p.in_stock,
        stock_text: p.stock_text,
        image_url: p.image_url,
        vat_included_pt: true,
      },
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    showBanner(err.detail || `Pin failed: HTTP ${res.status}`, true);
    return;
  }
  showBanner(`Pinned "${p.title}" (${formatEur(p.price_eur)}) to cart!`);
  await loadCartsIntoSelect();
}

async function init() {
  const stored = await chrome.storage.local.get("backendUrl");
  if (stored.backendUrl) {
    $("backend-url").value = stored.backendUrl;
  }

  $("port-8080-btn").addEventListener("click", async () => {
    await saveBackendUrl("http://127.0.0.1:8080");
    await checkBackendHealth();
    await loadCartsIntoSelect();
  });

  $("port-8000-btn").addEventListener("click", async () => {
    await saveBackendUrl("http://127.0.0.1:8000");
    await checkBackendHealth();
    await loadCartsIntoSelect();
  });

  $("backend-url").addEventListener("change", async () => {
    await saveBackendUrl(getBackendUrl());
    await checkBackendHealth();
    await loadCartsIntoSelect();
  });

  $("cart-select").addEventListener("change", populateSlotsSelect);
  $("slot-select").addEventListener("change", toggleNewSlotFields);

  $("send-search-btn").addEventListener("click", async () => {
    if (!extractedData) return;
    await sendSearchResults(extractedData.results || []);
  });

  $("pin-product-btn").addEventListener("click", pinProductToCart);

  $("send-single-search-btn").addEventListener("click", async () => {
    if (!extractedData || !extractedData.product) return;
    const p = extractedData.product;
    await sendSearchResults(
      [
        {
          store_id: extractedData.store_id,
          title: p.title,
          price_eur: p.price_eur,
          in_stock: p.in_stock,
          stock_text: p.stock_text,
          product_url: p.product_url,
          image_url: p.image_url,
          variant_label: p.variant_label,
          mpn: p.mpn,
          vat_included_pt: true,
        },
      ],
      p.mpn || p.title,
    );
  });

  await checkBackendHealth();
  await loadCartsIntoSelect();

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.id) {
    showBanner("No active browser tab found.", true);
    return;
  }

  try {
    const execResults = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      files: ["content/extractor.js"],
    });
    const payload = execResults && execResults[0] ? execResults[0].result : null;
    if (payload) {
      renderExtractedData(payload);
    } else {
      showBanner("Could not inspect this tab.", true);
    }
  } catch (err) {
    $("store-name").textContent = "Cannot inspect this page";
    $("tab-hint").textContent =
      "Open Bike24, Bike-Discount, Bike-Components, or Bikeinn first, then click this extension.";
    if (err && err.message && !err.message.includes("Cannot access")) {
      showBanner(err.message, true);
    }
  }
}

document.addEventListener("DOMContentLoaded", init);
