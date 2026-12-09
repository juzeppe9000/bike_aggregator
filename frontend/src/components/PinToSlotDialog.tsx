import { useEffect, useState } from "react";
import type { CartDetailRead, SearchResult } from "../api/types";
import { formatEur } from "../utils/format";
import { ModalDialog } from "./ModalDialog";

interface PinToSlotDialogProps {
  open: boolean;
  result: SearchResult | null;
  activeCart: CartDetailRead | null;
  defaultQuery: string;
  onClose: () => void;
  onPinToExistingSlot: (slotId: number, result: SearchResult) => Promise<void>;
  onCreateSlotAndPin: (
    payload: { label: string; mpn_or_query: string; quantity: number; is_bulky: boolean },
    result: SearchResult,
  ) => Promise<void>;
}

export function PinToSlotDialog({
  open,
  result,
  activeCart,
  defaultQuery,
  onClose,
  onPinToExistingSlot,
  onCreateSlotAndPin,
}: PinToSlotDialogProps) {
  const [mode, setMode] = useState<"existing" | "new">("new");
  const [selectedSlotId, setSelectedSlotId] = useState<number>(0);
  const [newLabel, setNewLabel] = useState("");
  const [newQty, setNewQty] = useState(1);
  const [newBulky, setNewBulky] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open || !result) return;
    const slots = activeCart?.slots || [];
    if (slots.length > 0) {
      setMode("existing");
      setSelectedSlotId(slots[0].id);
    } else {
      setMode("new");
    }
    setNewLabel(defaultQuery.trim() || result.title.slice(0, 60));
    setNewQty(1);
    setNewBulky(false);
  }, [open, result, activeCart, defaultQuery]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!result) return;
    setSaving(true);
    try {
      if (mode === "existing" && selectedSlotId > 0) {
        await onPinToExistingSlot(selectedSlotId, result);
      } else {
        await onCreateSlotAndPin(
          {
            label: newLabel.trim() || result.title.slice(0, 60),
            mpn_or_query: result.mpn || defaultQuery.trim(),
            quantity: newQty,
            is_bulky: newBulky,
          },
          result,
        );
      }
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      title={activeCart ? `Pin Result to "${activeCart.name}"` : "Pin Search Result"}
    >
      {result && (
        <form onSubmit={handleSubmit} className="space-y-4 text-sm">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="font-medium text-slate-900">{result.title}</div>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600">
              <span className="font-semibold text-slate-900 tabular-nums">
                {formatEur(result.price_eur)}
              </span>
              {result.variant_label && (
                <span className="rounded bg-white px-1.5 py-0.5 ring-1 ring-slate-200">
                  {result.variant_label}
                </span>
              )}
              {result.mpn && <span className="font-mono">MPN: {result.mpn}</span>}
              <span>{result.in_stock === false ? "Out of stock" : "In stock"}</span>
            </div>
          </div>

          {activeCart && activeCart.slots.length > 0 && (
            <fieldset className="space-y-2">
              <legend className="text-xs font-semibold text-slate-700">Destination</legend>
              <div className="flex gap-4">
                <label className="inline-flex items-center gap-1.5">
                  <input
                    type="radio"
                    name="pin-mode"
                    checked={mode === "existing"}
                    onChange={() => setMode("existing")}
                    className="accent-emerald-600"
                  />
                  <span>Existing Cart Slot</span>
                </label>
                <label className="inline-flex items-center gap-1.5">
                  <input
                    type="radio"
                    name="pin-mode"
                    checked={mode === "new"}
                    onChange={() => setMode("new")}
                    className="accent-emerald-600"
                  />
                  <span>Create New Slot</span>
                </label>
              </div>
            </fieldset>
          )}

          {mode === "existing" && activeCart && activeCart.slots.length > 0 ? (
            <div>
              <label htmlFor="existing-slot" className="mb-1 block text-xs font-medium text-slate-700">
                Select Cart Slot
              </label>
              <select
                id="existing-slot"
                value={selectedSlotId}
                onChange={(e) => setSelectedSlotId(Number(e.target.value))}
                className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm"
              >
                {activeCart.slots.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label} (x{s.quantity})
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div className="space-y-3">
              <div>
                <label htmlFor="new-slot-label" className="mb-1 block text-xs font-medium text-slate-700">
                  Slot Label *
                </label>
                <input
                  id="new-slot-label"
                  type="text"
                  required
                  value={newLabel}
                  onChange={(e) => setNewLabel(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm"
                />
              </div>
              <div className="flex items-center gap-4">
                <div className="w-28">
                  <label htmlFor="new-slot-qty" className="mb-1 block text-xs font-medium text-slate-700">
                    Quantity *
                  </label>
                  <input
                    id="new-slot-qty"
                    type="number"
                    min={1}
                    required
                    value={newQty}
                    onChange={(e) => setNewQty(Math.max(1, Number(e.target.value) || 1))}
                    className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm tabular-nums"
                  />
                </div>
                <div className="pt-5">
                  <label className="inline-flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={newBulky}
                      onChange={(e) => setNewBulky(e.target.checked)}
                      className="h-4 w-4 accent-emerald-600"
                    />
                    <span>Bulky item (wheels/frames/trainers)</span>
                  </label>
                </div>
              </div>
            </div>
          )}

          <div className="flex justify-end gap-2 border-t border-slate-200 pt-3">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving || !activeCart}
              className="rounded-md bg-emerald-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              {saving ? "Pinning..." : "Pin to Cart"}
            </button>
          </div>
        </form>
      )}
    </ModalDialog>
  );
}
