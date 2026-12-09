import { useCallback, useEffect, useState } from "react";
import {
  Bike,
  FolderPlus,
  RefreshCw,
  Search,
  ShoppingCart,
  Trash2,
} from "lucide-react";
import { api } from "./api/client";
import type {
  CartDetailRead,
  CartOptimizationResult,
  CartSummaryRead,
  SearchResult,
  SlotOfferUpsert,
  StorePatch,
  StoreRead,
  UnifiedSearchResponse,
} from "./api/types";
import { CartMatrix } from "./components/CartMatrix";
import { ModalDialog } from "./components/ModalDialog";
import { OptimizerPanel } from "./components/OptimizerPanel";
import { SearchView } from "./components/SearchView";
import { StoreStatusBar } from "./components/StoreStatusBar";

type ActiveTab = "cart" | "search";

export default function App() {
  const [stores, setStores] = useState<StoreRead[]>([]);
  const [carts, setCarts] = useState<CartSummaryRead[]>([]);
  const [activeCart, setActiveCart] = useState<CartDetailRead | null>(null);
  const [optimization, setOptimization] = useState<CartOptimizationResult | null>(null);

  const [tab, setTab] = useState<ActiveTab>("cart");
  const [maxStores, setMaxStores] = useState<number | null>(null);
  const [requireInStock, setRequireInStock] = useState(true);

  const [searchQuery, setSearchQuery] = useState("Shimano CN-HG701");
  const [targetSlotId, setTargetSlotId] = useState<number | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchResponse, setSearchResponse] = useState<UnifiedSearchResponse | null>(null);

  const [busyStoreId, setBusyStoreId] = useState<string | null>(null);
  const [refreshingPrices, setRefreshingPrices] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [newCartOpen, setNewCartOpen] = useState(false);
  const [newCartName, setNewCartName] = useState("");
  const [newCartDesc, setNewCartDesc] = useState("");

  const refreshStores = useCallback(async () => {
    const list = await api.listStores();
    setStores(list);
  }, []);

  const loadOptimization = useCallback(
    async (cartId: number, maxS: number | null, reqStock: boolean) => {
      const opt = await api.optimizeCart(cartId, {
        max_stores: maxS,
        require_in_stock: reqStock,
      });
      setOptimization(opt);
    },
    [],
  );

  const selectCart = useCallback(
    async (cartId: number, maxS = maxStores, reqStock = requireInStock) => {
      const detail = await api.getCart(cartId);
      setActiveCart((prev) => {
        if (prev && prev.id !== cartId) {
          setTargetSlotId(null);
        }
        return detail;
      });
      await loadOptimization(cartId, maxS, reqStock);
    },
    [loadOptimization, maxStores, requireInStock],
  );

  const loadInitial = useCallback(async () => {
    try {
      const [st, cs] = await Promise.all([api.listStores(), api.listCarts()]);
      setStores(st);
      setCarts(cs);
      if (cs.length > 0) {
        await selectCart(cs[0].id);
      } else {
        setActiveCart(null);
        setOptimization(null);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to connect to backend API");
    }
  }, [selectCart]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    if (activeCart) {
      void loadOptimization(activeCart.id, maxStores, requireInStock);
    }
  }, [activeCart, maxStores, requireInStock, loadOptimization]);

  const syncCartAndOptimize = async (updatedCart: CartDetailRead) => {
    setActiveCart(updatedCart);
    const [cs, opt] = await Promise.all([
      api.listCarts(),
      api.optimizeCart(updatedCart.id, {
        max_stores: maxStores,
        require_in_stock: requireInStock,
      }),
    ]);
    setCarts(cs);
    setOptimization(opt);
  };

  // Store actions
  const handleStartManualSetup = async (storeId: string) => {
    setBusyStoreId(storeId);
    setErrorMessage(null);
    try {
      const res = await api.startManualSetup(storeId);
      setStatusMessage(res.message);
      await refreshStores();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to start manual setup");
    } finally {
      setBusyStoreId(null);
    }
  };

  const handleFinishManualSetup = async (storeId: string) => {
    setBusyStoreId(storeId);
    setErrorMessage(null);
    try {
      const updated = await api.finishManualSetup(storeId, true);
      setStatusMessage(`Saved persistent session and confirmed Portugal VAT for ${updated.name}.`);
      await refreshStores();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to finish manual setup");
    } finally {
      setBusyStoreId(null);
    }
  };

  const handleUpdateStore = async (storeId: string, patch: StorePatch) => {
    setErrorMessage(null);
    const updated = await api.updateStore(storeId, patch);
    setStores((prev) => prev.map((s) => (s.id === storeId ? updated : s)));
    if (activeCart) {
      await loadOptimization(activeCart.id, maxStores, requireInStock);
    }
    setStatusMessage(`Updated Portugal shipping rules for ${updated.name}.`);
  };

  // Search actions
  const handleRunSearch = async (q: string, forceRefresh: boolean) => {
    setSearching(true);
    setErrorMessage(null);
    try {
      const res = await api.searchStores({ query: q, limit: 10, force_refresh: forceRefresh });
      setSearchResponse(res);
      await refreshStores();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Search failed");
    } finally {
      setSearching(false);
    }
  };

  const handleSyncCachedSearch = useCallback(
    async (q: string) => {
      if (!q.trim()) return;
      try {
        const res = await api.getCachedSearch(q.trim(), 15);
        setSearchResponse(res);
        await refreshStores();
      } catch {
        // ignore silent background sync errors
      }
    },
    [refreshStores],
  );

  useEffect(() => {
    const onFocus = () => {
      if (activeCart) {
        void selectCart(activeCart.id, maxStores, requireInStock);
      }
      if (tab === "search" && searchResponse?.query) {
        void handleSyncCachedSearch(searchResponse.query);
      }
    };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [activeCart, maxStores, requireInStock, selectCart, tab, searchResponse?.query, handleSyncCachedSearch]);

  const buildOfferFromSearch = (r: SearchResult): SlotOfferUpsert => ({
    status: "pinned",
    product_url: r.product_url,
    product_title: r.title,
    variant_label: r.variant_label,
    mpn: r.mpn,
    unit_price_eur: r.price_eur,
    in_stock: r.in_stock,
    stock_text: r.stock_text,
    image_url: r.image_url,
    vat_included_pt: r.vat_included_pt,
  });

  const handlePinToExistingSlot = async (slotId: number, result: SearchResult) => {
    if (!activeCart) return;
    const updated = await api.upsertSlotOffer(
      activeCart.id,
      slotId,
      result.store_id,
      buildOfferFromSearch(result),
    );
    await syncCartAndOptimize(updated);
    setStatusMessage(`Pinned "${result.title}" (${result.store_id}) to cart.`);
  };

  const handleCreateSlotAndPin = async (
    payload: { label: string; mpn_or_query: string; quantity: number; is_bulky: boolean },
    result: SearchResult,
  ) => {
    if (!activeCart) return;
    const withSlot = await api.addSlot(activeCart.id, payload);
    const createdSlot = withSlot.slots[withSlot.slots.length - 1];
    if (!createdSlot) return;
    const updated = await api.upsertSlotOffer(
      activeCart.id,
      createdSlot.id,
      result.store_id,
      buildOfferFromSearch(result),
    );
    await syncCartAndOptimize(updated);
    setStatusMessage(`Created slot "${createdSlot.label}" and pinned "${result.title}".`);
  };

  // Cart & Slot CRUD
  const handleCreateCart = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCartName.trim()) return;
    setErrorMessage(null);
    const created = await api.createCart({
      name: newCartName.trim(),
      description: newCartDesc.trim() || null,
    });
    setNewCartName("");
    setNewCartDesc("");
    setNewCartOpen(false);
    await syncCartAndOptimize(created);
    setTab("cart");
    setStatusMessage(`Created cart "${created.name}".`);
  };

  const handleDeleteActiveCart = async () => {
    if (!activeCart) return;
    const deletedName = activeCart.name;
    await api.deleteCart(activeCart.id);
    const cs = await api.listCarts();
    setCarts(cs);
    if (cs.length > 0) {
      await selectCart(cs[0].id);
    } else {
      setActiveCart(null);
      setOptimization(null);
    }
    setStatusMessage(`Deleted cart "${deletedName}".`);
  };

  const handleRefreshCartPrices = async () => {
    if (!activeCart) return;
    setRefreshingPrices(true);
    setErrorMessage(null);
    try {
      const res = await api.refreshCartPrices(activeCart.id);
      await selectCart(activeCart.id);
      await refreshStores();
      setStatusMessage(
        `Price refresh complete: ${res.updated_count} updated, ${res.blocked_count} bot-blocked, ${res.error_count} errors.`,
      );
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to refresh prices");
    } finally {
      setRefreshingPrices(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-slate-900 text-white">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-600 text-white">
              <Bike className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight">
                EU Bike Parts Comparator &amp; Cart Optimizer
              </h1>
              <p className="text-xs text-slate-300">
                Portugal Turnkey Pricing (EUR • 23% PT VAT + PT Shipping)
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {carts.length > 0 && (
              <div className="flex items-center gap-1.5">
                <label htmlFor="cart-selector" className="sr-only">
                  Active Cart
                </label>
                <select
                  id="cart-selector"
                  value={activeCart?.id || ""}
                  onChange={(e) => void selectCart(Number(e.target.value))}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-sm font-medium text-white"
                >
                  {carts.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.slot_count})
                    </option>
                  ))}
                </select>
                {activeCart && (
                  <button
                    type="button"
                    onClick={handleDeleteActiveCart}
                    title="Delete current cart"
                    aria-label="Delete current cart"
                    className="rounded-lg border border-slate-700 bg-slate-800 p-2 text-slate-300 hover:bg-rose-900/60 hover:text-white"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </div>
            )}

            <button
              type="button"
              onClick={() => setNewCartOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-500"
            >
              <FolderPlus className="h-4 w-4" />
              New Cart
            </button>

            {activeCart && (
              <button
                type="button"
                disabled={refreshingPrices}
                onClick={handleRefreshCartPrices}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-sm font-medium text-slate-100 hover:bg-slate-700 disabled:opacity-50"
              >
                <RefreshCw className={`h-4 w-4 ${refreshingPrices ? "animate-spin" : ""}`} />
                {refreshingPrices ? "Refreshing..." : "Refresh Prices"}
              </button>
            )}
          </div>
        </div>
      </header>

      <StoreStatusBar
        stores={stores}
        busyStoreId={busyStoreId}
        onStartManualSetup={handleStartManualSetup}
        onFinishManualSetup={handleFinishManualSetup}
        onUpdateStore={handleUpdateStore}
      />

      <main className="mx-auto max-w-[1440px] space-y-5 px-4 py-5 sm:px-6">
        {(statusMessage || errorMessage) && (
          <div className="space-y-2">
            {statusMessage && (
              <div
                role="status"
                aria-live="polite"
                className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs font-medium text-emerald-900"
              >
                <span>{statusMessage}</span>
                <button
                  type="button"
                  onClick={() => setStatusMessage(null)}
                  className="ml-4 text-emerald-700 underline"
                >
                  Dismiss
                </button>
              </div>
            )}
            {errorMessage && (
              <div
                role="alert"
                className="flex items-center justify-between rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-xs font-medium text-rose-900"
              >
                <span>{errorMessage}</span>
                <button
                  type="button"
                  onClick={() => setErrorMessage(null)}
                  className="ml-4 text-rose-700 underline"
                >
                  Dismiss
                </button>
              </div>
            )}
          </div>
        )}

        <nav aria-label="Workspace views" className="flex gap-2 border-b border-slate-200">
          <button
            type="button"
            onClick={() => setTab("cart")}
            className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-semibold transition ${
              tab === "cart"
                ? "border-emerald-600 text-emerald-700"
                : "border-transparent text-slate-600 hover:text-slate-900"
            }`}
          >
            <ShoppingCart className="h-4 w-4" />
            Cart Builder &amp; Optimizer
          </button>
          <button
            type="button"
            onClick={() => setTab("search")}
            className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-semibold transition ${
              tab === "search"
                ? "border-emerald-600 text-emerald-700"
                : "border-transparent text-slate-600 hover:text-slate-900"
            }`}
          >
            <Search className="h-4 w-4" />
            Unified Multi-Store Search
          </button>
        </nav>

        {tab === "search" ? (
          <SearchView
            query={searchQuery}
            onQueryChange={setSearchQuery}
            searching={searching}
            searchResponse={searchResponse}
            stores={stores}
            activeCart={activeCart}
            targetSlot={activeCart?.slots.find((s) => s.id === targetSlotId) ?? null}
            onClearTargetSlot={() => setTargetSlotId(null)}
            onBackToCart={() => setTab("cart")}
            onRunSearch={handleRunSearch}
            onSyncCached={handleSyncCachedSearch}
            onStartManualSetup={handleStartManualSetup}
            onPinToExistingSlot={handlePinToExistingSlot}
            onCreateSlotAndPin={handleCreateSlotAndPin}
            onMarkUnavailable={async (slotId, storeId) => {
              if (!activeCart) return;
              const slot = activeCart.slots.find((s) => s.id === slotId);
              const updated = await api.upsertSlotOffer(
                activeCart.id,
                slotId,
                storeId,
                {
                  status: "unavailable",
                  product_title: slot?.label ?? null,
                  unit_price_eur: null,
                  in_stock: false,
                },
              );
              await syncCartAndOptimize(updated);
              const storeName = stores.find((s) => s.id === storeId)?.name ?? storeId;
              setStatusMessage(
                `Marked "${slot?.label ?? "item"}" as not available on ${storeName}`,
              );
            }}
          />
        ) : activeCart ? (
          <div className="space-y-5">
            <CartMatrix
              cart={activeCart}
              stores={stores}
              optimization={optimization}
              onAddSlot={async (payload) => {
                const updated = await api.addSlot(activeCart.id, payload);
                await syncCartAndOptimize(updated);
              }}
              onUpdateSlot={async (slotId, payload) => {
                const updated = await api.updateSlot(activeCart.id, slotId, payload);
                await syncCartAndOptimize(updated);
              }}
              onDeleteSlot={async (slotId) => {
                const updated = await api.deleteSlot(activeCart.id, slotId);
                if (targetSlotId === slotId) setTargetSlotId(null);
                await syncCartAndOptimize(updated);
              }}
              onSaveOffer={async (slotId, storeId, payload) => {
                const updated = await api.upsertSlotOffer(
                  activeCart.id,
                  slotId,
                  storeId,
                  payload,
                );
                await syncCartAndOptimize(updated);
              }}
              onDeleteOffer={async (slotId, storeId) => {
                const updated = await api.deleteSlotOffer(activeCart.id, slotId, storeId);
                await syncCartAndOptimize(updated);
              }}
              onSearchSlot={(q, slotId) => {
                setTargetSlotId(slotId);
                setSearchQuery(q);
                setTab("search");
                void handleSyncCachedSearch(q);
              }}
            />

            <OptimizerPanel
              cart={activeCart}
              optimization={optimization}
              maxStores={maxStores}
              requireInStock={requireInStock}
              onMaxStoresChange={setMaxStores}
              onRequireInStockChange={setRequireInStock}
              onSaveShippingOverride={async (storeId, overrideEur, note) => {
                const updated = await api.upsertShippingOverride(activeCart.id, storeId, {
                  override_shipping_eur: overrideEur,
                  note,
                });
                await syncCartAndOptimize(updated);
              }}
              onDeleteShippingOverride={async (storeId) => {
                const updated = await api.deleteShippingOverride(activeCart.id, storeId);
                await syncCartAndOptimize(updated);
              }}
            />
          </div>
        ) : (
          <section className="mx-auto max-w-lg rounded-xl border border-slate-200 bg-white p-6 text-center shadow-xs">
            <h2 className="text-base font-semibold text-slate-900">No Saved Carts Yet</h2>
            <p className="mt-1 text-sm text-slate-600">
              Create your first build or upgrade cart (e.g. &ldquo;Gravel Drivetrain Upgrade&rdquo;)
              to compare single-store vs split-cart turnkey prices to Portugal.
            </p>
            <button
              type="button"
              onClick={() => setNewCartOpen(true)}
              className="mt-4 inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700"
            >
              <FolderPlus className="h-4 w-4" />
              Create Your First Cart
            </button>
          </section>
        )}
      </main>

      <ModalDialog open={newCartOpen} onClose={() => setNewCartOpen(false)} title="Create New Cart">
        <form onSubmit={handleCreateCart} className="space-y-4 text-sm">
          <div>
            <label htmlFor="cart-name-input" className="mb-1 block text-xs font-medium text-slate-700">
              Cart / Build Name *
            </label>
            <input
              id="cart-name-input"
              name="name"
              type="text"
              required
              autoFocus
              placeholder='e.g. "Gravel Drivetrain Upgrade"'
              value={newCartName}
              onChange={(e) => setNewCartName(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="cart-desc-input" className="mb-1 block text-xs font-medium text-slate-700">
              Notes (optional)
            </label>
            <textarea
              id="cart-desc-input"
              name="description"
              rows={2}
              value={newCartDesc}
              onChange={(e) => setNewCartDesc(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 border-t border-slate-200 pt-3">
            <button
              type="button"
              onClick={() => setNewCartOpen(false)}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-md bg-emerald-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-emerald-700"
            >
              Create Cart
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
