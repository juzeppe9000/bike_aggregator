import { useEffect, useState } from "react";
import { Download, ExternalLink, Trash2 } from "lucide-react";
import { api } from "../api/client";
import type {
  CartSlotRead,
  OfferStatus,
  ProductSnapshot,
  SlotOfferRead,
  SlotOfferUpsert,
  StoreRead,
} from "../api/types";
import { formatEur } from "../utils/format";
import { ModalDialog } from "./ModalDialog";

interface EditOfferDialogProps {
  open: boolean;
  slot: CartSlotRead | null;
  store: StoreRead | null;
  existingOffer: SlotOfferRead | null;
  onClose: () => void;
  onSaveOffer: (slotId: number, storeId: string, payload: SlotOfferUpsert) => Promise<void>;
  onDeleteOffer: (slotId: number, storeId: string) => Promise<void>;
}

export function EditOfferDialog({
  open,
  slot,
  store,
  existingOffer,
  onClose,
  onSaveOffer,
  onDeleteOffer,
}: EditOfferDialogProps) {
  const [productUrl, setProductUrl] = useState("");
  const [productTitle, setProductTitle] = useState("");
  const [variantLabel, setVariantLabel] = useState("");
  const [mpn, setMpn] = useState("");
  const [unitPrice, setUnitPrice] = useState("");
  const [stockChoice, setStockChoice] = useState<"in_stock" | "out_of_stock" | "unknown">("in_stock");
  const [stockText, setStockText] = useState("");
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<ProductSnapshot | null>(null);
  const [fetching, setFetching] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open || !slot || !store) return;
    setSnapshot(null);
    setFetchError(null);
    if (existingOffer) {
      setProductUrl(existingOffer.product_url || "");
      setProductTitle(existingOffer.product_title || slot.label);
      setVariantLabel(existingOffer.variant_label || "");
      setMpn(existingOffer.mpn || slot.mpn_or_query || "");
      setUnitPrice(
        existingOffer.unit_price_eur != null ? String(existingOffer.unit_price_eur) : "",
      );
      setStockChoice(
        existingOffer.in_stock === true
          ? "in_stock"
          : existingOffer.in_stock === false
            ? "out_of_stock"
            : "unknown",
      );
      setStockText(existingOffer.stock_text || "");
      setImageUrl(existingOffer.image_url);
    } else {
      setProductUrl("");
      setProductTitle(slot.label);
      setVariantLabel("");
      setMpn(slot.mpn_or_query || "");
      setUnitPrice("");
      setStockChoice("in_stock");
      setStockText("");
      setImageUrl(null);
    }
  }, [open, slot, store, existingOffer]);

  const handleFetchUrl = async () => {
    if (!productUrl.trim() || !store) return;
    setFetching(true);
    setFetchError(null);
    try {
      const snap = await api.inspectProductUrl(productUrl.trim(), store.id);
      setSnapshot(snap);
      if (snap.title) setProductTitle(snap.title);
      if (snap.price_eur != null) setUnitPrice(String(snap.price_eur));
      if (snap.variant_label) setVariantLabel(snap.variant_label);
      if (snap.mpn) setMpn(snap.mpn);
      if (snap.image_url) setImageUrl(snap.image_url);
      if (snap.in_stock === true) setStockChoice("in_stock");
      else if (snap.in_stock === false) setStockChoice("out_of_stock");
      else setStockChoice("unknown");
      setStockText(snap.stock_text || "");
    } catch (err) {
      setFetchError(err instanceof Error ? err.message : "Failed to fetch product details");
    } finally {
      setFetching(false);
    }
  };

  const applyVariant = (vIdx: number) => {
    if (!snapshot) return;
    const v = snapshot.variants[vIdx];
    if (!v) return;
    setVariantLabel(v.label);
    if (v.price_eur != null) setUnitPrice(String(v.price_eur));
    if (v.mpn) setMpn(v.mpn);
    if (v.url) setProductUrl(v.url);
    if (v.in_stock === true) setStockChoice("in_stock");
    else if (v.in_stock === false) setStockChoice("out_of_stock");
    if (v.stock_text) setStockText(v.stock_text);
  };

  const submitStatus = async (status: OfferStatus) => {
    if (!slot || !store) return;
    setSaving(true);
    try {
      const parsedPrice = unitPrice.trim() === "" ? null : Number(unitPrice);
      const inStockVal =
        stockChoice === "in_stock" ? true : stockChoice === "out_of_stock" ? false : null;
      await onSaveOffer(slot.id, store.id, {
        status,
        product_url: productUrl.trim() || null,
        product_title: productTitle.trim() || slot.label,
        variant_label: variantLabel.trim() || null,
        mpn: mpn.trim() || null,
        unit_price_eur: status === "pinned" ? parsedPrice : null,
        in_stock: status === "pinned" ? inStockVal : false,
        stock_text: stockText.trim() || null,
        image_url: imageUrl,
        vat_included_pt: true,
      });
      onClose();
    } finally {
      setSaving(false);
    }
  };

  const handleFormSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitStatus("pinned");
  };

  const handleRemove = async () => {
    if (!slot || !store) return;
    setSaving(true);
    try {
      await onDeleteOffer(slot.id, store.id);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      title={slot && store ? `${slot.label} @ ${store.name}` : "Edit Offer"}
      maxWidthClass="max-w-2xl"
    >
      {slot && store && (
        <form onSubmit={handleFormSubmit} className="space-y-4 text-sm">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <label htmlFor="offer-url" className="mb-1 block text-xs font-semibold text-slate-700">
              Product URL (Paste direct link &amp; optionally fetch live PT price)
            </label>
            <div className="flex flex-col gap-2 sm:flex-row">
              <input
                id="offer-url"
                name="product_url"
                type="url"
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                placeholder={store.base_url}
                value={productUrl}
                onChange={(e) => setProductUrl(e.target.value)}
                className="flex-1 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              />
              <button
                type="button"
                disabled={fetching || !productUrl.trim()}
                onClick={handleFetchUrl}
                className="inline-flex items-center justify-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5" />
                {fetching ? "Fetching..." : "Fetch Live Details"}
              </button>
              {productUrl.trim() && (
                <a
                  href={productUrl.trim()}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center justify-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  Open
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              )}
            </div>
            {fetchError && (
              <p role="alert" className="mt-1.5 text-xs text-rose-700">
                {fetchError}
              </p>
            )}
            {snapshot && snapshot.variants.length > 1 && (
              <div className="mt-2.5">
                <div className="mb-1 text-[11px] font-semibold text-slate-600">
                  Detected Variants (click to select):
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {snapshot.variants.map((v, i) => (
                    <button
                      key={`${v.label}-${v.mpn || i}`}
                      type="button"
                      onClick={() => applyVariant(i)}
                      className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs hover:border-emerald-500 hover:bg-emerald-50"
                    >
                      {v.label} {v.mpn ? `(${v.mpn})` : ""} — {formatEur(v.price_eur)}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label htmlFor="offer-title" className="mb-1 block text-xs font-medium text-slate-700">
                Product Title *
              </label>
              <input
                id="offer-title"
                name="product_title"
                type="text"
                required
                value={productTitle}
                onChange={(e) => setProductTitle(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm"
              />
            </div>

            <div>
              <label htmlFor="offer-price" className="mb-1 block text-xs font-medium text-slate-700">
                Unit Price (€ incl. 23% PT VAT) *
              </label>
              <input
                id="offer-price"
                name="unit_price_eur"
                type="number"
                step="0.01"
                min="0"
                required
                value={unitPrice}
                onChange={(e) => setUnitPrice(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm tabular-nums"
              />
            </div>

            <div>
              <label htmlFor="offer-stock" className="mb-1 block text-xs font-medium text-slate-700">
                Stock Status
              </label>
              <select
                id="offer-stock"
                name="stock"
                value={stockChoice}
                onChange={(e) =>
                  setStockChoice(e.target.value as "in_stock" | "out_of_stock" | "unknown")
                }
                className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm"
              >
                <option value="in_stock">In stock</option>
                <option value="out_of_stock">Out of stock</option>
                <option value="unknown">Unknown / Manual</option>
              </select>
            </div>

            <div>
              <label htmlFor="offer-variant" className="mb-1 block text-xs font-medium text-slate-700">
                Variant (e.g. 28mm, 116 Links, 11-34T)
              </label>
              <input
                id="offer-variant"
                name="variant_label"
                type="text"
                value={variantLabel}
                onChange={(e) => setVariantLabel(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm"
              />
            </div>

            <div>
              <label htmlFor="offer-mpn" className="mb-1 block text-xs font-medium text-slate-700">
                MPN / SKU
              </label>
              <input
                id="offer-mpn"
                name="mpn"
                type="text"
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                value={mpn}
                onChange={(e) => setMpn(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-2.5 py-2 font-mono text-sm"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-3">
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={saving}
                onClick={() => submitStatus("unavailable")}
                className="rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-800 hover:bg-amber-100"
              >
                Mark Unavailable
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => submitStatus("skipped")}
                className="rounded-md border border-slate-300 bg-slate-100 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-200"
              >
                Skip Store
              </button>
              {existingOffer && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={handleRemove}
                  className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Clear
                </button>
              )}
            </div>

            <div className="flex gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-md bg-emerald-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                {saving ? "Saving..." : "Save Pin"}
              </button>
            </div>
          </div>
        </form>
      )}
    </ModalDialog>
  );
}
