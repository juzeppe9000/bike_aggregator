import { useState } from "react";
import { AlertCircle, CheckCircle2, ExternalLink, Pencil, RotateCcw, Sparkles } from "lucide-react";
import type { CartDetailRead, CartOptimizationResult } from "../api/types";
import { formatEur } from "../utils/format";

interface OptimizerPanelProps {
  cart: CartDetailRead;
  optimization: CartOptimizationResult | null;
  maxStores: number | null;
  requireInStock: boolean;
  onMaxStoresChange: (val: number | null) => void;
  onRequireInStockChange: (val: boolean) => void;
  onSaveShippingOverride: (
    storeId: string,
    overrideEur: number | null,
    note?: string,
  ) => Promise<void>;
  onDeleteShippingOverride: (storeId: string) => Promise<void>;
}

export function OptimizerPanel({
  cart,
  optimization,
  maxStores,
  requireInStock,
  onMaxStoresChange,
  onRequireInStockChange,
  onSaveShippingOverride,
  onDeleteShippingOverride,
}: OptimizerPanelProps) {
  const [editingOverrideStore, setEditingOverrideStore] = useState<string | null>(null);
  const [overrideInput, setOverrideInput] = useState("");

  const overrideMap = new Map(cart.shipping_overrides.map((o) => [o.store_id, o]));

  const startEditOverride = (storeId: string, currentVal: number) => {
    const existing = overrideMap.get(storeId);
    setEditingOverrideStore(storeId);
    setOverrideInput(
      existing?.override_shipping_eur != null
        ? String(existing.override_shipping_eur)
        : String(currentVal),
    );
  };

  const commitOverride = async (storeId: string) => {
    const num = Number(overrideInput);
    if (!Number.isNaN(num) && num >= 0) {
      await onSaveShippingOverride(storeId, num, "Manual cart override");
    }
    setEditingOverrideStore(null);
  };

  const split = optimization?.optimal_split || null;
  const bestSingle = optimization?.best_single_store || null;

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
      {/* Smart Split-Cart Hero */}
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs lg:col-span-7">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-emerald-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              Smart Split-Cart Turnkey Plan (Portugal 23% VAT)
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs">
            <div
              role="group"
              aria-label="Max stores to split across"
              className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5"
            >
              {[
                { label: "1 Store", val: 1 },
                { label: "2 Stores", val: 2 },
                { label: "Any", val: null },
              ].map((opt) => {
                const active = maxStores === opt.val;
                return (
                  <button
                    key={opt.label}
                    type="button"
                    onClick={() => onMaxStoresChange(opt.val)}
                    className={`rounded-md px-2.5 py-1 font-medium transition ${
                      active
                        ? "bg-white text-slate-900 shadow-xs"
                        : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>

            <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-700">
              <input
                type="checkbox"
                checked={requireInStock}
                onChange={(e) => onRequireInStockChange(e.target.checked)}
                className="h-3.5 w-3.5 accent-emerald-600"
              />
              <span>In-stock only</span>
            </label>
          </div>
        </div>

        {optimization && optimization.unfulfillable_slot_ids.length > 0 && (
          <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <div>
              <strong>
                {optimization.unfulfillable_slot_ids.length} slot(s) need a valid pinned offer
              </strong>{" "}
              (or uncheck &ldquo;In-stock only&rdquo; / mark skipped) before a full turnkey split can
              be computed.
            </div>
          </div>
        )}

        {split ? (
          <div className="mt-4 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-emerald-200 bg-emerald-50/60 p-4">
              <div>
                <div className="text-xs font-medium text-emerald-800">
                  Optimal Turnkey Total ({split.stores_used.length}{" "}
                  {split.stores_used.length === 1 ? "store" : "stores"})
                </div>
                <div className="mt-0.5 text-2xl font-bold text-slate-900 tabular-nums">
                  {formatEur(split.turnkey_total_eur)}
                </div>
                <div className="mt-1 text-xs text-slate-600 tabular-nums">
                  Items: {formatEur(split.items_subtotal_eur)} + PT Shipping:{" "}
                  {split.has_estimated_shipping_range
                    ? `${formatEur(split.shipping_min_total_eur)}–${formatEur(split.shipping_max_total_eur)}`
                    : formatEur(split.shipping_total_eur)}
                </div>
              </div>

              <div className="text-right">
                {bestSingle ? (
                  split.savings_vs_best_single_store_eur != null &&
                  split.savings_vs_best_single_store_eur > 0 ? (
                    <div className="rounded-lg bg-emerald-600 px-3 py-2 text-white">
                      <div className="text-[11px] font-medium opacity-90">
                        Savings vs {bestSingle.store_name}
                      </div>
                      <div className="text-base font-bold tabular-nums">
                        {formatEur(split.savings_vs_best_single_store_eur)} (
                        {split.savings_pct?.toFixed(1)}%)
                      </div>
                    </div>
                  ) : (
                    <div className="rounded-lg border border-emerald-300 bg-white px-3 py-2 text-xs font-medium text-emerald-800">
                      Single store ({bestSingle.store_name}) is already optimal
                    </div>
                  )
                ) : (
                  <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-800">
                    No single store carries all items
                  </div>
                )}
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {split.store_groups.map((grp) => (
                <div
                  key={grp.store_id}
                  className="rounded-lg border border-slate-200 bg-slate-50/50 p-3 text-xs"
                >
                  <div className="flex items-center justify-between border-b border-slate-200 pb-2">
                    <span className="font-semibold text-slate-900">{grp.store_name}</span>
                    <span className="font-bold text-slate-900 tabular-nums">
                      {formatEur(grp.store_total_eur)}
                    </span>
                  </div>
                  <ul className="mt-2 space-y-1.5">
                    {grp.items.map((item) => (
                      <li key={item.slot_id} className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <span className="font-medium text-slate-800">
                            {item.quantity}× {item.slot_label}
                          </span>
                          {item.variant_label && (
                            <span className="ml-1 text-[11px] text-slate-500">
                              ({item.variant_label})
                            </span>
                          )}
                          {item.product_url && (
                            <a
                              href={item.product_url}
                              target="_blank"
                              rel="noreferrer"
                              aria-label={`Open ${item.slot_label}`}
                              className="ml-1 inline-block align-middle text-slate-400 hover:text-slate-700"
                            >
                              <ExternalLink className="h-3 w-3" />
                            </a>
                          )}
                        </div>
                        <span className="shrink-0 font-medium text-slate-900 tabular-nums">
                          {formatEur(item.line_total_eur)}
                        </span>
                      </li>
                    ))}
                  </ul>
                  <div className="mt-2.5 flex items-center justify-between border-t border-slate-200 pt-2 text-[11px] text-slate-600 tabular-nums">
                    <span>
                      PT Shipping{" "}
                      {grp.shipping_is_override
                        ? "(Override)"
                        : grp.shipping.is_estimated_range
                          ? `(${formatEur(grp.shipping.min_cost_eur)}–${formatEur(grp.shipping.max_cost_eur)})`
                          : ""}
                    </span>
                    <span className="font-semibold text-slate-800">
                      {formatEur(grp.shipping.cost_eur)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="py-8 text-center text-xs text-slate-500">
            Pin offers across stores in the matrix above to calculate your optimal Portugal turnkey
            cost.
          </div>
        )}
      </section>

      {/* Single-Store Comparison Table */}
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs lg:col-span-5">
        <h2 id="single-store-table-title" className="text-sm font-semibold text-slate-900">
          Single-Store Turnkey Comparison
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">
          Full cart from one store + Portugal shipping (override shipping inline if needed).
        </p>

        <div
          tabIndex={0}
          role="region"
          aria-labelledby="single-store-table-title"
          className="mt-3 overflow-x-auto"
        >
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-slate-600">
                <th scope="col" className="py-2 pr-2 font-semibold">
                  Store
                </th>
                <th scope="col" className="px-2 py-2 text-right font-semibold">
                  Items
                </th>
                <th scope="col" className="px-2 py-2 text-right font-semibold">
                  PT Ship
                </th>
                <th scope="col" className="py-2 pl-2 text-right font-semibold">
                  Turnkey
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(optimization?.single_store_options || []).map((opt) => {
                const isBest = bestSingle?.store_id === opt.store_id;
                const isEditingOv = editingOverrideStore === opt.store_id;
                const hasOv = opt.shipping_is_override;
                return (
                  <tr key={opt.store_id} className={isBest ? "bg-emerald-50/50" : ""}>
                    <th scope="row" className="py-2.5 pr-2 font-medium text-slate-900">
                      <div>{opt.store_name}</div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[10px]">
                        {opt.is_complete ? (
                          <span className="inline-flex items-center gap-0.5 font-medium text-emerald-700">
                            <CheckCircle2 className="h-3 w-3" />
                            Complete
                          </span>
                        ) : (
                          <span className="font-medium text-rose-700">
                            {opt.missing_slot_ids.length > 0
                              ? `Missing ${opt.missing_slot_ids.length}`
                              : ""}
                            {opt.missing_slot_ids.length > 0 && opt.out_of_stock_slot_ids.length > 0
                              ? " • "
                              : ""}
                            {opt.out_of_stock_slot_ids.length > 0
                              ? `OOS ${opt.out_of_stock_slot_ids.length}`
                              : ""}
                          </span>
                        )}
                      </div>
                    </th>
                    <td className="px-2 py-2.5 text-right text-slate-700 tabular-nums">
                      {formatEur(opt.items_subtotal_eur)}
                    </td>
                    <td className="px-2 py-2.5 text-right tabular-nums">
                      {isEditingOv ? (
                        <div className="flex items-center justify-end gap-1">
                          <input
                            type="number"
                            step="0.01"
                            min="0"
                            aria-label={`Override shipping for ${opt.store_name}`}
                            value={overrideInput}
                            onChange={(e) => setOverrideInput(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                commitOverride(opt.store_id);
                              }
                            }}
                            className="w-16 rounded border border-slate-300 px-1 py-0.5 text-right text-xs"
                          />
                          <button
                            type="button"
                            onClick={() => commitOverride(opt.store_id)}
                            className="rounded bg-emerald-600 px-1.5 py-0.5 text-[10px] font-medium text-white"
                          >
                            Ok
                          </button>
                        </div>
                      ) : (
                        <div className="inline-flex items-center justify-end gap-1">
                          <span className={hasOv ? "font-semibold text-amber-700" : "text-slate-700"}>
                            {formatEur(opt.shipping.cost_eur)}
                          </span>
                          <button
                            type="button"
                            title="Override Portugal shipping for this cart"
                            aria-label={`Override shipping for ${opt.store_name}`}
                            onClick={() => startEditOverride(opt.store_id, opt.shipping.cost_eur)}
                            className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                          >
                            <Pencil className="h-3 w-3" />
                          </button>
                          {hasOv && (
                            <button
                              type="button"
                              title="Reset shipping override"
                              aria-label={`Reset shipping override for ${opt.store_name}`}
                              onClick={() => onDeleteShippingOverride(opt.store_id)}
                              className="rounded p-0.5 text-amber-600 hover:bg-amber-50"
                            >
                              <RotateCcw className="h-3 w-3" />
                            </button>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 pl-2 text-right font-bold text-slate-900 tabular-nums">
                      {opt.matched_slot_ids.length > 0 ? formatEur(opt.turnkey_total_eur) : "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
