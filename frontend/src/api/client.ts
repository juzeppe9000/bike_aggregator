import type {
  CartDetailRead,
  CartOptimizationResult,
  CartRefreshResponse,
  CartSummaryRead,
  ManualSetupStartResponse,
  ProductSnapshot,
  SlotOfferUpsert,
  StorePatch,
  StoreRead,
  UnifiedSearchResponse,
} from "./types";

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || "";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // ignore non-json error bodies
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  // Stores & Manual Setup
  listStores: () => request<StoreRead[]>("/api/stores"),
  updateStore: (storeId: string, payload: StorePatch) =>
    request<StoreRead>(`/api/stores/${encodeURIComponent(storeId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  startManualSetup: (storeId: string) =>
    request<ManualSetupStartResponse>(`/api/stores/${encodeURIComponent(storeId)}/manual-setup/start`, {
      method: "POST",
    }),
  finishManualSetup: (storeId: string, ptConfirmed = true) =>
    request<StoreRead>(`/api/stores/${encodeURIComponent(storeId)}/manual-setup/finish`, {
      method: "POST",
      body: JSON.stringify({ pt_confirmed: ptConfirmed }),
    }),

  // Search & URL Inspection
  searchStores: (payload: {
    query: string;
    store_ids?: string[];
    limit?: number;
    force_refresh?: boolean;
  }) =>
    request<UnifiedSearchResponse>("/api/search", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getCachedSearch: (query: string, limit = 10) => {
    const qs = new URLSearchParams({ query, limit: String(limit) });
    return request<UnifiedSearchResponse>(`/api/search/cached?${qs.toString()}`);
  },
  inspectProductUrl: (url: string, storeId?: string) =>
    request<ProductSnapshot>("/api/products/inspect", {
      method: "POST",
      body: JSON.stringify({ url, store_id: storeId || null }),
    }),

  // Carts & Slots
  listCarts: () => request<CartSummaryRead[]>("/api/carts"),
  getCart: (cartId: number) => request<CartDetailRead>(`/api/carts/${cartId}`),
  createCart: (payload: { name: string; description?: string | null }) =>
    request<CartDetailRead>("/api/carts", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateCart: (cartId: number, payload: { name?: string; description?: string | null }) =>
    request<CartDetailRead>(`/api/carts/${cartId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteCart: (cartId: number) =>
    request<void>(`/api/carts/${cartId}`, {
      method: "DELETE",
    }),

  addSlot: (
    cartId: number,
    payload: { label: string; mpn_or_query?: string | null; quantity?: number; is_bulky?: boolean },
  ) =>
    request<CartDetailRead>(`/api/carts/${cartId}/slots`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateSlot: (
    cartId: number,
    slotId: number,
    payload: { label?: string; mpn_or_query?: string | null; quantity?: number; is_bulky?: boolean },
  ) =>
    request<CartDetailRead>(`/api/carts/${cartId}/slots/${slotId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteSlot: (cartId: number, slotId: number) =>
    request<CartDetailRead>(`/api/carts/${cartId}/slots/${slotId}`, {
      method: "DELETE",
    }),

  upsertSlotOffer: (cartId: number, slotId: number, storeId: string, payload: SlotOfferUpsert) =>
    request<CartDetailRead>(
      `/api/carts/${cartId}/slots/${slotId}/offers/${encodeURIComponent(storeId)}`,
      {
        method: "PUT",
        body: JSON.stringify(payload),
      },
    ),
  deleteSlotOffer: (cartId: number, slotId: number, storeId: string) =>
    request<CartDetailRead>(
      `/api/carts/${cartId}/slots/${slotId}/offers/${encodeURIComponent(storeId)}`,
      {
        method: "DELETE",
      },
    ),

  upsertShippingOverride: (
    cartId: number,
    storeId: string,
    payload: { override_shipping_eur: number | null; note?: string | null },
  ) =>
    request<CartDetailRead>(`/api/carts/${cartId}/shipping-overrides/${encodeURIComponent(storeId)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteShippingOverride: (cartId: number, storeId: string) =>
    request<CartDetailRead>(`/api/carts/${cartId}/shipping-overrides/${encodeURIComponent(storeId)}`, {
      method: "DELETE",
    }),

  refreshCartPrices: (cartId: number) =>
    request<CartRefreshResponse>(`/api/carts/${cartId}/refresh`, {
      method: "POST",
    }),
  optimizeCart: (cartId: number, params: { max_stores?: number | null; require_in_stock?: boolean }) => {
    const qs = new URLSearchParams();
    if (params.max_stores !== undefined && params.max_stores !== null) {
      qs.set("max_stores", String(params.max_stores));
    }
    if (params.require_in_stock !== undefined) {
      qs.set("require_in_stock", String(params.require_in_stock));
    }
    const queryStr = qs.toString();
    return request<CartOptimizationResult>(
      `/api/carts/${cartId}/optimize${queryStr ? `?${queryStr}` : ""}`,
    );
  },
};
