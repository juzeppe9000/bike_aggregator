import { useState } from "react";
import { ArrowLeft, Check, DownloadCloud, ExternalLink, Pin, RefreshCw, Search, ShieldAlert, X } from "lucide-react";
import type {
  CartDetailRead,
  CartSlotRead,
  SearchResult,
  StoreRead,
  UnifiedSearchResponse,
} from "../api/types";
import { formatEur } from "../utils/format";
import { buildStoreSearchUrl } from "../utils/storeUrls";
import { PinToSlotDialog } from "./PinToSlotDialog";

interface SearchViewProps {
  query: string;
  onQueryChange: (q: string) => void;
  searching: boolean;
  searchResponse: UnifiedSearchResponse | null;
  stores: StoreRead[];
  activeCart: CartDetailRead | null;
  targetSlot: CartSlotRead | null;
  onClearTargetSlot: () => void;
  onBackToCart: () => void;
  onRunSearch: (query: string, forceRefresh: boolean) => Promise<void>;
  onSyncCached: (query: string) => Promise<void>;
  onStartManualSetup: (storeId: string) => Promise<void>;
  onPinToExistingSlot: (slotId: number, result: SearchResult) => Promise<void>;
  onCreateSlotAndPin: (
    payload: { label: string; mpn_or_query: string; quantity: number; is_bulky: boolean },
    result: SearchResult,
  ) => Promise<void>;
  onMarkUnavailable: (slotId: number, storeId: string) => Promise<void>;
}

export function SearchView({
  query,
  onQueryChange,
  searching,
  searchResponse,
  stores,
  activeCart,
  targetSlot,
  onClearTargetSlot,
  onBackToCart,
  onRunSearch,
  onSyncCached,
  onStartManualSetup,
  onPinToExistingSlot,
  onCreateSlotAndPin,
  onMarkUnavailable,
}: SearchViewProps) {
  const [markingStoreId, setMarkingStoreId] = useState<string | null>(null);
  const [forceRefresh, setForceRefresh] = useState(false);
  const [pinTarget, setPinTarget] = useState<SearchResult | null>(null);
  const [pinningKey, setPinningKey] = useState<string | null>(null);

  const handleDirectPin = async (item: SearchResult) => {
    if (!targetSlot) {
      setPinTarget(item);
      return;
    }
    const key = `${item.store_id}:${item.product_url}`;
    setPinningKey(key);
    try {
      await onPinToExistingSlot(targetSlot.id, item);
    } finally {
      setPinningKey(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    await onRunSearch(query.trim(), forceRefresh);
  };

  const storeMap = new Map(stores.map((s) => [s.id, s]));

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <search>
          <form onSubmit={handleSubmit} className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <label htmlFor="unified-search-q" className="mb-1 block text-xs font-semibold text-slate-700">
                Search Bike Parts (Keyword, Model, or MPN/EAN)
              </label>
              <div className="relative">
                <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  id="unified-search-q"
                  name="q"
                  type="search"
                  required
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  placeholder='e.g. "Shimano CN-HG701" or "Continental GP5000 28mm"'
                  value={query}
                  onChange={(e) => onQueryChange(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 py-2.5 pr-3 pl-9 text-sm focus:border-emerald-600 focus:outline-none focus:ring-1 focus:ring-emerald-600"
                />
              </div>
            </div>

            <div className="flex items-center gap-3">
              <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={forceRefresh}
                  onChange={(e) => setForceRefresh(e.target.checked)}
                  className="h-4 w-4 accent-emerald-600"
                />
                <span>Bypass Cache</span>
              </label>

              <button
                type="submit"
                disabled={searching || !query.trim()}
                className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                <RefreshCw className={`h-4 w-4 ${searching ? "animate-spin" : ""}`} />
                {searching ? "Searching..." : "Search Stores"}
              </button>

              <button
                type="button"
                disabled={searching || !query.trim()}
                onClick={() => void onSyncCached(query)}
                title="Refresh results imported from the Chrome extension"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <DownloadCloud className="h-4 w-4" />
                Sync Imported
              </button>
            </div>
          </form>
        </search>
        {targetSlot && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
            <div className="flex items-center gap-2">
              <Pin className="h-3.5 w-3.5 text-emerald-700" />
              <span>
                Pinning directly to slot: <strong>{targetSlot.label}</strong> (x{targetSlot.quantity})
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onBackToCart}
                className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2.5 py-1 font-medium text-white hover:bg-emerald-700"
              >
                <ArrowLeft className="h-3 w-3" />
                Back to Cart
              </button>
              <button
                type="button"
                onClick={onClearTargetSlot}
                className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-white px-2 py-1 font-medium text-emerald-800 hover:bg-emerald-100"
              >
                <X className="h-3 w-3" />
                Clear target slot
              </button>
            </div>
          </div>
        )}
        {!activeCart && (
          <p className="mt-2 text-xs text-amber-700">
            Create or select a Cart first to pin search results into slots.
          </p>
        )}
      </section>

      {searchResponse && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
          {searchResponse.stores.map((col) => {
            const storeMeta = storeMap.get(col.store_id);
            const storeSearchUrl = buildStoreSearchUrl(col.store_id, searchResponse.query || query);
            return (
              <div
                key={col.store_id}
                className="flex flex-col rounded-xl border border-slate-200 bg-white shadow-xs"
              >
                <div className="flex items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-3.5 py-2.5">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <h2 className="truncate text-sm font-semibold text-slate-900">
                      {col.store_name}
                    </h2>
                    <a
                      href={storeSearchUrl}
                      target="_blank"
                      rel="noreferrer"
                      title={`Open "${searchResponse.query || query}" on ${col.store_name}`}
                      className="inline-flex shrink-0 items-center gap-0.5 rounded px-1.5 py-0.5 text-[11px] font-medium text-slate-600 hover:bg-slate-200 hover:text-slate-900"
                    >
                      Open
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>
                  {col.status === "ok" ? (
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        col.cached
                          ? "bg-slate-200 text-slate-700"
                          : "bg-emerald-100 text-emerald-800"
                      }`}
                    >
                      {col.cached ? "Cached" : "Live"} ({col.results.length})
                    </span>
                  ) : col.status === "bot_blocked" ? (
                    <span className="shrink-0 rounded-full bg-rose-100 px-2 py-0.5 text-[11px] font-medium text-rose-800">
                      Bot Blocked
                    </span>
                  ) : col.status === "skipped" ? (
                    <span className="shrink-0 rounded-full bg-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                      Not Cached
                    </span>
                  ) : (
                    <span className="shrink-0 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                      Error
                    </span>
                  )}
                </div>

                <div className="flex-1 space-y-2.5 p-3">
                  {col.status === "bot_blocked" && (
                    <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
                      <div className="flex items-center gap-1.5 font-semibold">
                        <ShieldAlert className="h-4 w-4 text-rose-600" />
                        Automated access blocked
                      </div>
                      <p className="mt-1 text-rose-800">
                        Open this search in your Chrome tab, then click the{" "}
                        <strong>EU Bike Parts Collector</strong> extension to send results here
                        with 1 click.
                      </p>
                      <div className="mt-2.5 flex flex-wrap gap-2">
                        <a
                          href={storeSearchUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800"
                        >
                          Open Search on {col.store_name}
                          <ExternalLink className="h-3 w-3" />
                        </a>
                        {storeMeta && !storeMeta.manual_session_active && (
                          <button
                            type="button"
                            onClick={() => onStartManualSetup(col.store_id)}
                            className="rounded bg-white px-2.5 py-1 text-xs font-medium text-rose-800 ring-1 ring-rose-300 hover:bg-rose-100"
                          >
                            Manual Setup
                          </button>
                        )}
                      </div>
                    </div>
                  )}

                  {col.status === "skipped" && (
                    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                      <p>No imported results cached for this query yet.</p>
                      <a
                        href={storeSearchUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-2 inline-flex items-center gap-1 rounded bg-white px-2.5 py-1 text-xs font-medium text-slate-800 ring-1 ring-slate-300 hover:bg-slate-100"
                      >
                        Open Search on {col.store_name}
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    </div>
                  )}

                  {col.status === "error" && (
                    <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                      {col.error || "Unknown search error"}
                    </div>
                  )}

                  {col.status === "ok" && col.results.length === 0 && (
                    <p className="py-6 text-center text-xs text-slate-500">
                      No matching products found.
                    </p>
                  )}

                  {col.results.map((item, idx) => {
                    const key = `${item.store_id}:${item.product_url}`;
                    const isPinning = pinningKey === key;
                    const alreadyPinned = Boolean(
                      targetSlot?.offers.some(
                        (o) =>
                          o.store_id === item.store_id &&
                          o.status === "pinned" &&
                          o.product_url === item.product_url,
                      ),
                    );
                    return (
                    <article
                      key={`${item.product_url}-${idx}`}
                      className="flex flex-col gap-2 rounded-lg border border-slate-200 p-2.5 transition hover:border-slate-300"
                    >
                      <div className="flex gap-2.5">
                        {item.image_url ? (
                          <img
                            src={item.image_url}
                            alt=""
                            loading="lazy"
                            className="h-14 w-14 shrink-0 rounded border border-slate-100 bg-white object-contain"
                          />
                        ) : (
                          <div className="h-14 w-14 shrink-0 rounded border border-slate-100 bg-slate-50" />
                        )}
                        <div className="min-w-0 flex-1">
                          <a
                            href={item.product_url}
                            target="_blank"
                            rel="noreferrer"
                            className="line-clamp-2 text-xs font-medium text-slate-900 hover:text-emerald-700"
                          >
                            {item.title}
                          </a>
                          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                            {item.variant_label && (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">
                                {item.variant_label}
                              </span>
                            )}
                            {item.mpn && <span className="font-mono">{item.mpn}</span>}
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center justify-between border-t border-slate-100 pt-2">
                        <div>
                          <div className="text-sm font-bold text-slate-900 tabular-nums">
                            {formatEur(item.price_eur)}
                          </div>
                          <div
                            className={`text-[11px] font-medium ${
                              item.in_stock === false
                                ? "text-rose-600"
                                : item.in_stock === true
                                  ? "text-emerald-700"
                                  : "text-slate-500"
                            }`}
                          >
                            {item.stock_text || (item.in_stock === false ? "Out of stock" : "PT 23% VAT")}
                          </div>
                        </div>

                        <div className="flex items-center gap-1.5">
                          <a
                            href={item.product_url}
                            target="_blank"
                            rel="noreferrer"
                            aria-label={`Open ${item.title} on ${col.store_name}`}
                            className="rounded border border-slate-200 p-1.5 text-slate-500 hover:bg-slate-50 hover:text-slate-800"
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                          <button
                            type="button"
                            disabled={!activeCart || isPinning}
                            onClick={() => void handleDirectPin(item)}
                            className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition disabled:opacity-40 ${
                              alreadyPinned
                                ? "bg-emerald-100 text-emerald-800 ring-1 ring-emerald-300 hover:bg-emerald-200"
                                : "bg-emerald-600 text-white hover:bg-emerald-700"
                            }`}
                          >
                            {alreadyPinned ? (
                              <>
                                <Check className="h-3 w-3" />
                                Pinned
                              </>
                            ) : (
                              <>
                                <Pin className="h-3 w-3" />
                                {isPinning ? "Pinning..." : "Pin"}
                              </>
                            )}
                          </button>
                        </div>
                      </div>
                    </article>
                    );
                  })}
                </div>
                {targetSlot && (() => {
                  const existingOffer = targetSlot.offers.find(
                    (o) => o.store_id === col.store_id,
                  );
                  const isUnavailable = existingOffer?.status === "unavailable";
                  const isMarking = markingStoreId === col.store_id;
                  return (
                    <div className="mt-auto border-t border-slate-100 bg-slate-50/60 px-3 py-2">
                      {isUnavailable ? (
                        <div className="flex items-center justify-center gap-1 rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-800">
                          <X className="h-3.5 w-3.5" />
                          Marked unavailable for {targetSlot.label}
                        </div>
                      ) : (
                        <button
                          type="button"
                          disabled={isMarking}
                          onClick={async () => {
                            setMarkingStoreId(col.store_id);
                            try {
                              await onMarkUnavailable(targetSlot.id, col.store_id);
                            } finally {
                              setMarkingStoreId(null);
                            }
                          }}
                          className="flex w-full items-center justify-center gap-1.5 rounded border border-amber-200 bg-white px-2.5 py-1.5 text-xs font-medium text-amber-800 hover:border-amber-300 hover:bg-amber-50 disabled:opacity-50"
                        >
                          <X className="h-3.5 w-3.5" />
                          {isMarking
                            ? "Marking..."
                            : `Not available in ${col.store_name}`}
                        </button>
                      )}
                    </div>
                  );
                })()}
              </div>
            );
          })}
        </div>
      )}

      <PinToSlotDialog
        open={pinTarget !== null}
        result={pinTarget}
        activeCart={activeCart}
        defaultQuery={searchResponse?.query || query}
        onClose={() => setPinTarget(null)}
        onPinToExistingSlot={onPinToExistingSlot}
        onCreateSlotAndPin={onCreateSlotAndPin}
      />
    </div>
  );
}
