import { useState } from "react";
import {
  Check,
  ExternalLink,
  Minus,
  Package,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import type {
  CartDetailRead,
  CartOptimizationResult,
  CartSlotRead,
  SlotOfferRead,
  SlotOfferUpsert,
  StoreRead,
} from "../api/types";
import { formatEur } from "../utils/format";
import { buildStoreSearchUrl } from "../utils/storeUrls";
import { EditOfferDialog } from "./EditOfferDialog";

interface CartMatrixProps {
  cart: CartDetailRead;
  stores: StoreRead[];
  optimization: CartOptimizationResult | null;
  onAddSlot: (payload: {
    label: string;
    mpn_or_query?: string | null;
    quantity: number;
    is_bulky: boolean;
  }) => Promise<void>;
  onUpdateSlot: (
    slotId: number,
    payload: { quantity?: number; is_bulky?: boolean; label?: string },
  ) => Promise<void>;
  onDeleteSlot: (slotId: number) => Promise<void>;
  onSaveOffer: (slotId: number, storeId: string, payload: SlotOfferUpsert) => Promise<void>;
  onDeleteOffer: (slotId: number, storeId: string) => Promise<void>;
  onSearchSlot: (query: string, slotId: number) => void;
}

export function CartMatrix({
  cart,
  stores,
  optimization,
  onAddSlot,
  onUpdateSlot,
  onDeleteSlot,
  onSaveOffer,
  onDeleteOffer,
  onSearchSlot,
}: CartMatrixProps) {
  const [newLabel, setNewLabel] = useState("");
  const [newQuery, setNewQuery] = useState("");
  const [newQty, setNewQty] = useState(1);
  const [newBulky, setNewBulky] = useState(false);
  const [adding, setAdding] = useState(false);

  const [editingCell, setEditingCell] = useState<{
    slot: CartSlotRead;
    store: StoreRead;
    offer: SlotOfferRead | null;
  } | null>(null);

  const enabledStores = stores.filter((s) => s.enabled);

  // Map (slotId:storeId) -> true if picked by optimal_split
  const winningMap = new Set<string>();
  if (optimization?.optimal_split) {
    for (const a of optimization.optimal_split.assignments) {
      winningMap.add(`${a.slot_id}:${a.store_id}`);
    }
  }

  const handleAddSlotSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newLabel.trim()) return;
    setAdding(true);
    try {
      await onAddSlot({
        label: newLabel.trim(),
        mpn_or_query: newQuery.trim() || newLabel.trim(),
        quantity: newQty,
        is_bulky: newBulky,
      });
      setNewLabel("");
      setNewQuery("");
      setNewQty(1);
      setNewBulky(false);
    } finally {
      setAdding(false);
    }
  };

  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
        <div>
          <h2 id="cart-matrix-caption" className="text-sm font-semibold text-slate-900">
            Cart Slots × Store Matrix
          </h2>
          <p className="text-xs text-slate-500">
            Pin matching products/variants per store, paste direct URLs, or enter manual quotes.
          </p>
        </div>
        <span className="text-xs font-medium text-slate-600 tabular-nums">
          {cart.slots.length} {cart.slots.length === 1 ? "slot" : "slots"}
        </span>
      </div>

      {/* Add new Cart Slot inline bar */}
      <form
        onSubmit={handleAddSlotSubmit}
        className="flex flex-wrap items-end gap-2.5 border-b border-slate-200 bg-slate-50/70 px-4 py-3 text-xs"
      >
        <div className="min-w-[180px] flex-1">
          <label htmlFor="add-slot-label" className="mb-1 block font-medium text-slate-700">
            New Part Slot *
          </label>
          <input
            id="add-slot-label"
            type="text"
            required
            placeholder='e.g. "11-speed Chain"'
            value={newLabel}
            onChange={(e) => setNewLabel(e.target.value)}
            className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
          />
        </div>

        <div className="min-w-[180px] flex-1">
          <label htmlFor="add-slot-query" className="mb-1 block font-medium text-slate-700">
            Search Query / MPN
          </label>
          <input
            id="add-slot-query"
            type="text"
            autoCorrect="off"
            autoCapitalize="none"
            spellCheck={false}
            placeholder='e.g. "Shimano CN-HG701"'
            value={newQuery}
            onChange={(e) => setNewQuery(e.target.value)}
            className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
          />
        </div>

        <div className="w-20">
          <label htmlFor="add-slot-qty" className="mb-1 block font-medium text-slate-700">
            Qty
          </label>
          <input
            id="add-slot-qty"
            type="number"
            min={1}
            required
            value={newQty}
            onChange={(e) => setNewQty(Math.max(1, Number(e.target.value) || 1))}
            className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm tabular-nums"
          />
        </div>

        <label className="inline-flex h-[34px] cursor-pointer items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 text-xs font-medium text-slate-700">
          <input
            type="checkbox"
            checked={newBulky}
            onChange={(e) => setNewBulky(e.target.checked)}
            className="h-3.5 w-3.5 accent-emerald-600"
          />
          <span>Bulky</span>
        </label>

        <button
          type="submit"
          disabled={adding || !newLabel.trim()}
          className="inline-flex h-[34px] items-center gap-1.5 rounded-md bg-slate-900 px-3.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          <Plus className="h-3.5 w-3.5" />
          Add Slot
        </button>
      </form>

      {cart.slots.length === 0 ? (
        <div className="p-8 text-center text-sm text-slate-500">
          No part slots yet. Add a slot above or search stores and click <strong>Pin</strong>.
        </div>
      ) : (
        <div
          tabIndex={0}
          role="region"
          aria-labelledby="cart-matrix-caption"
          className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-emerald-600"
        >
          <table className="w-full min-w-[760px] border-separate border-spacing-0 text-left text-xs">
            <thead>
              <tr className="bg-slate-50 text-slate-600">
                <th
                  scope="col"
                  className="sticky left-0 z-10 min-w-[230px] border-b border-r border-slate-200 bg-slate-50 px-4 py-2.5 font-semibold"
                >
                  Part Slot
                </th>
                {enabledStores.map((st) => (
                  <th
                    key={st.id}
                    scope="col"
                    className="min-w-[180px] border-b border-slate-200 px-3 py-2.5 font-semibold"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-slate-900">{st.name}</span>
                      {st.last_status === "bot_blocked" && (
                        <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-medium text-rose-700">
                          Manual/Setup
                        </span>
                      )}
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {cart.slots.map((slot) => {
                const offerMap = new Map(slot.offers.map((o) => [o.store_id, o]));
                return (
                  <tr key={slot.id} className="group hover:bg-slate-50/40">
                    <th
                      scope="row"
                      className="sticky left-0 z-10 border-b border-r border-slate-200 bg-white px-4 py-3 align-top font-normal group-hover:bg-slate-50"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-semibold text-slate-900">{slot.label}</div>
                          {slot.mpn_or_query && slot.mpn_or_query !== slot.label && (
                            <div className="mt-0.5 truncate font-mono text-[11px] text-slate-500">
                              {slot.mpn_or_query}
                            </div>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => onDeleteSlot(slot.id)}
                          aria-label={`Delete slot ${slot.label}`}
                          className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        <div className="inline-flex items-center rounded border border-slate-200 bg-slate-50">
                          <button
                            type="button"
                            aria-label={`Decrease quantity for ${slot.label}`}
                            onClick={() =>
                              onUpdateSlot(slot.id, { quantity: Math.max(1, slot.quantity - 1) })
                            }
                            className="px-1.5 py-0.5 text-slate-600 hover:bg-slate-200"
                          >
                            <Minus className="h-3 w-3" />
                          </button>
                          <span className="px-2 font-semibold text-slate-900 tabular-nums">
                            x{slot.quantity}
                          </span>
                          <button
                            type="button"
                            aria-label={`Increase quantity for ${slot.label}`}
                            onClick={() => onUpdateSlot(slot.id, { quantity: slot.quantity + 1 })}
                            className="px-1.5 py-0.5 text-slate-600 hover:bg-slate-200"
                          >
                            <Plus className="h-3 w-3" />
                          </button>
                        </div>

                        <button
                          type="button"
                          onClick={() => onUpdateSlot(slot.id, { is_bulky: !slot.is_bulky })}
                          className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium ${
                            slot.is_bulky
                              ? "bg-amber-100 text-amber-800 ring-1 ring-amber-300"
                              : "bg-slate-100 text-slate-500 hover:text-slate-800"
                          }`}
                        >
                          <Package className="h-3 w-3" />
                          {slot.is_bulky ? "Bulky" : "Std"}
                        </button>

                        <button
                          type="button"
                          onClick={() => onSearchSlot(slot.mpn_or_query || slot.label, slot.id)}
                          className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-slate-200"
                        >
                          <Search className="h-3 w-3" />
                          Find
                        </button>
                      </div>
                    </th>

                    {enabledStores.map((st) => {
                      const offer = offerMap.get(st.id) || null;
                      const isWinner = winningMap.has(`${slot.id}:${st.id}`);

                      return (
                        <td
                          key={st.id}
                          className={`border-b border-slate-200 px-3 py-3 align-top ${
                            isWinner ? "bg-emerald-50/70" : ""
                          }`}
                        >
                          {offer && offer.status === "pinned" ? (
                            <div className="space-y-1">
                              <div className="flex items-start justify-between gap-1">
                                <div>
                                  <span className="text-sm font-bold text-slate-900 tabular-nums">
                                    {formatEur(offer.unit_price_eur)}
                                  </span>
                                  {slot.quantity > 1 && offer.unit_price_eur != null && (
                                    <span className="ml-1 text-[11px] text-slate-500 tabular-nums">
                                      ({formatEur(offer.unit_price_eur * slot.quantity)} tot)
                                    </span>
                                  )}
                                </div>
                                {isWinner && (
                                  <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                                    <Check className="h-2.5 w-2.5" />
                                    Best
                                  </span>
                                )}
                              </div>

                              <div className="line-clamp-2 text-[11px] font-medium text-slate-800">
                                {offer.product_title || slot.label}
                              </div>

                              <div className="flex flex-wrap items-center gap-1 text-[10px]">
                                {offer.variant_label && (
                                  <span className="rounded bg-white px-1 py-0.5 text-slate-600 ring-1 ring-slate-200">
                                    {offer.variant_label}
                                  </span>
                                )}
                                <span
                                  className={
                                    offer.in_stock === false
                                      ? "font-semibold text-rose-600"
                                      : offer.in_stock === true
                                        ? "font-medium text-emerald-700"
                                        : "text-slate-500"
                                  }
                                >
                                  {offer.in_stock === false
                                    ? "Out of stock"
                                    : offer.stock_text || "In stock"}
                                </span>
                              </div>

                              <div className="flex items-center gap-2 pt-1">
                                <button
                                  type="button"
                                  onClick={() => setEditingCell({ slot, store: st, offer })}
                                  className="text-[11px] font-medium text-emerald-700 hover:underline"
                                >
                                  Edit
                                </button>
                                {offer.product_url && (
                                  <a
                                    href={offer.product_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    aria-label={`Open pinned link on ${st.name}`}
                                    className="text-slate-400 hover:text-slate-700"
                                  >
                                    <ExternalLink className="h-3 w-3" />
                                  </a>
                                )}
                              </div>
                            </div>
                          ) : offer && offer.status === "unavailable" ? (
                            <div className="space-y-1.5">
                              <button
                                type="button"
                                onClick={() => setEditingCell({ slot, store: st, offer })}
                                className="w-full rounded border border-amber-200 bg-amber-50 px-2 py-1.5 text-left text-[11px] font-medium text-amber-800 hover:bg-amber-100"
                              >
                                Unavailable (edit)
                              </button>
                              <a
                                href={buildStoreSearchUrl(st.id, slot.mpn_or_query || slot.label)}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-600 hover:text-slate-900 hover:underline"
                              >
                                Open Search
                                <ExternalLink className="h-3 w-3" />
                              </a>
                            </div>
                          ) : offer && offer.status === "skipped" ? (
                            <div className="space-y-1.5">
                              <button
                                type="button"
                                onClick={() => setEditingCell({ slot, store: st, offer })}
                                className="w-full rounded border border-slate-200 bg-slate-100 px-2 py-1.5 text-left text-[11px] text-slate-500 hover:bg-slate-200"
                              >
                                Skipped (edit)
                              </button>
                              <a
                                href={buildStoreSearchUrl(st.id, slot.mpn_or_query || slot.label)}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-600 hover:text-slate-900 hover:underline"
                              >
                                Open Search
                                <ExternalLink className="h-3 w-3" />
                              </a>
                            </div>
                          ) : (
                            <div className="space-y-1.5">
                              <a
                                href={buildStoreSearchUrl(st.id, slot.mpn_or_query || slot.label)}
                                target="_blank"
                                rel="noreferrer"
                                title={`Open "${slot.mpn_or_query || slot.label}" on ${st.name}`}
                                className="flex w-full items-center justify-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 py-1.5 text-[11px] font-medium text-slate-700 hover:border-slate-300 hover:bg-slate-100 hover:text-slate-900"
                              >
                                Open Search
                                <ExternalLink className="h-3 w-3" />
                              </a>
                              <div className="grid grid-cols-2 gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => setEditingCell({ slot, store: st, offer: null })}
                                  className="rounded border border-dashed border-slate-300 px-1.5 py-1.5 text-center text-[11px] font-medium text-slate-500 hover:border-emerald-500 hover:bg-emerald-50/40 hover:text-emerald-700"
                                >
                                  + Pin / Manual
                                </button>
                                <button
                                  type="button"
                                  onClick={() =>
                                    void onSaveOffer(slot.id, st.id, {
                                      status: "unavailable",
                                      product_title: slot.label,
                                      unit_price_eur: null,
                                      in_stock: false,
                                    })
                                  }
                                  title={`Mark "${slot.label}" as not available on ${st.name}`}
                                  className="rounded border border-amber-200 bg-amber-50/50 px-1.5 py-1.5 text-center text-[11px] font-medium text-amber-800 hover:border-amber-300 hover:bg-amber-100/70"
                                >
                                  Not available
                                </button>
                              </div>
                            </div>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <EditOfferDialog
        open={editingCell !== null}
        slot={editingCell?.slot || null}
        store={editingCell?.store || null}
        existingOffer={editingCell?.offer || null}
        onClose={() => setEditingCell(null)}
        onSaveOffer={onSaveOffer}
        onDeleteOffer={onDeleteOffer}
      />
    </section>
  );
}
