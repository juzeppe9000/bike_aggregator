import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Monitor,
  Settings,
  ShieldAlert,
} from "lucide-react";
import type {
  BrowserConfig,
  BrowserEngine,
  ShippingRuleConfig,
  StorePatch,
  StoreRead,
} from "../api/types";
import { formatShippingRuleShort } from "../utils/format";
import { ModalDialog } from "./ModalDialog";

interface StoreStatusBarProps {
  stores: StoreRead[];
  busyStoreId: string | null;
  onStartManualSetup: (storeId: string) => Promise<void>;
  onFinishManualSetup: (storeId: string) => Promise<void>;
  onUpdateStore: (storeId: string, patch: StorePatch) => Promise<void>;
}

export function StoreStatusBar({
  stores,
  busyStoreId,
  onStartManualSetup,
  onFinishManualSetup,
  onUpdateStore,
}: StoreStatusBarProps) {
  const [editingStore, setEditingStore] = useState<StoreRead | null>(null);
  const [enabledDraft, setEnabledDraft] = useState(true);
  const [ruleDraft, setRuleDraft] = useState<ShippingRuleConfig | null>(null);
  const [browserDraft, setBrowserDraft] = useState<BrowserConfig | null>(null);
  const [saving, setSaving] = useState(false);

  const openSettings = (store: StoreRead) => {
    setEditingStore(store);
    setEnabledDraft(store.enabled);
    setRuleDraft({ ...store.shipping_rules });
    setBrowserDraft({
      engine: store.browser_config?.engine ?? "chromium",
      channel: store.browser_config?.channel ?? null,
      executable_path: store.browser_config?.executable_path ?? null,
      headless: store.browser_config?.headless ?? true,
    });
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingStore || !ruleDraft || !browserDraft) return;
    setSaving(true);
    try {
      await onUpdateStore(editingStore.id, {
        enabled: enabledDraft,
        shipping_rules: ruleDraft,
        browser_config: {
          engine: browserDraft.engine,
          channel: browserDraft.channel?.trim() ? browserDraft.channel.trim() : null,
          executable_path: browserDraft.executable_path?.trim()
            ? browserDraft.executable_path.trim()
            : null,
          headless: browserDraft.headless,
        },
      });
      setEditingStore(null);
    } finally {
      setSaving(false);
    }
  };

  return (
    <section
      aria-label="Store session status and Portugal shipping configuration"
      className="border-b border-slate-200 bg-white"
    >
      <div className="mx-auto max-w-[1440px] px-4 py-3 sm:px-6">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-medium text-slate-600">
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 font-semibold text-emerald-700 ring-1 ring-emerald-200">
              PT Delivery • EUR • 23% VAT
            </span>
            <span>Persistent browser profiles per store</span>
          </div>
          <span className="text-xs text-slate-500">
            Click <strong>Manual Setup</strong> on gated stores to confirm Portugal or clear checks once
          </span>
        </div>

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
          {stores.map((store) => {
            const isBusy = busyStoreId === store.id;
            const isBlocked = store.last_status === "bot_blocked";
            return (
              <div
                key={store.id}
                className={`flex flex-col justify-between rounded-lg border px-3 py-2.5 text-xs transition ${
                  !store.enabled
                    ? "border-slate-200 bg-slate-50 opacity-65"
                    : isBlocked
                      ? "border-rose-200 bg-rose-50/40"
                      : store.pt_confirmed
                        ? "border-emerald-200 bg-emerald-50/30"
                        : "border-slate-200 bg-white"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate font-semibold text-slate-900">{store.name}</span>
                      <a
                        href={store.base_url}
                        target="_blank"
                        rel="noreferrer"
                        aria-label={`Open ${store.name}`}
                        className="text-slate-400 hover:text-slate-700"
                      >
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-600 tabular-nums">
                      PT Shipping: {formatShippingRuleShort(store.shipping_rules)}
                      {store.shipping_rules.bulky_surcharge_eur > 0
                        ? ` (+€${store.shipping_rules.bulky_surcharge_eur.toFixed(0)} bulky)`
                        : ""}
                    </div>
                    <div className="mt-0.5 truncate text-[11px] text-slate-500">
                      Browser: <span className="font-medium text-slate-700">{store.browser_config?.engine ?? "chromium"}</span>
                      {store.browser_config?.executable_path
                        ? " • custom"
                        : store.browser_config?.channel
                          ? ` • ${store.browser_config.channel}`
                          : ""}
                      {store.browser_config && !store.browser_config.headless ? " (headed)" : ""}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => openSettings(store)}
                    title="Edit store & Portugal shipping rules"
                    aria-label={`Configure ${store.name}`}
                    className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                  >
                    <Settings className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="mt-2 flex items-center justify-between gap-2">
                  {store.manual_session_active ? (
                    <span className="inline-flex items-center gap-1 font-medium text-amber-700">
                      <Monitor className="h-3.5 w-3.5" />
                      Setup window open
                    </span>
                  ) : isBlocked ? (
                    <span
                      title={store.last_error || "Bot protection detected"}
                      className="inline-flex items-center gap-1 font-medium text-rose-700"
                    >
                      <ShieldAlert className="h-3.5 w-3.5" />
                      Blocked (use Setup / Manual)
                    </span>
                  ) : store.pt_confirmed ? (
                    <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      PT Confirmed
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 font-medium text-amber-700">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      Unverified
                    </span>
                  )}

                  {store.manual_session_active ? (
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => onFinishManualSetup(store.id)}
                      className="rounded bg-emerald-600 px-2 py-1 text-[11px] font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
                    >
                      {isBusy ? "Saving..." : "Finish & Confirm PT"}
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => onStartManualSetup(store.id)}
                      className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    >
                      {isBusy ? "Opening..." : "Manual Setup"}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <ModalDialog
        open={editingStore !== null}
        onClose={() => setEditingStore(null)}
        title={editingStore ? `${editingStore.name} — Settings & PT Shipping` : "Store Settings"}
      >
        {editingStore && ruleDraft && browserDraft && (
          <form onSubmit={handleSaveSettings} className="space-y-4 text-sm">
            <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5">
              <input
                id="store-enabled"
                name="enabled"
                type="checkbox"
                checked={enabledDraft}
                onChange={(e) => setEnabledDraft(e.target.checked)}
                className="h-4 w-4 accent-emerald-600"
              />
              <label htmlFor="store-enabled" className="font-medium text-slate-800">
                Enable this store in search & optimizer
              </label>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="ship-model" className="mb-1 block text-xs font-medium text-slate-700">
                  Portugal Shipping Model
                </label>
                <select
                  id="ship-model"
                  name="model"
                  value={ruleDraft.model}
                  onChange={(e) =>
                    setRuleDraft({
                      ...ruleDraft,
                      model: e.target.value as ShippingRuleConfig["model"],
                    })
                  }
                  className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm"
                >
                  <option value="flat_rate">Flat Rate</option>
                  <option value="tiered_threshold">Tiered Threshold</option>
                  <option value="weight_range">Estimated Weight Range</option>
                </select>
              </div>

              <div>
                <label htmlFor="ship-base" className="mb-1 block text-xs font-medium text-slate-700">
                  Base Rate (€)
                </label>
                <input
                  id="ship-base"
                  name="base_rate_eur"
                  type="number"
                  step="0.01"
                  min="0"
                  required
                  value={ruleDraft.base_rate_eur}
                  onChange={(e) =>
                    setRuleDraft({ ...ruleDraft, base_rate_eur: Number(e.target.value) || 0 })
                  }
                  className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm tabular-nums"
                />
              </div>

              {ruleDraft.model === "weight_range" && (
                <div>
                  <label htmlFor="ship-max" className="mb-1 block text-xs font-medium text-slate-700">
                    Max Estimated Rate (€)
                  </label>
                  <input
                    id="ship-max"
                    name="max_rate_eur"
                    type="number"
                    step="0.01"
                    min="0"
                    value={ruleDraft.max_rate_eur ?? ""}
                    onChange={(e) =>
                      setRuleDraft({
                        ...ruleDraft,
                        max_rate_eur: e.target.value === "" ? null : Number(e.target.value),
                      })
                    }
                    className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm tabular-nums"
                  />
                </div>
              )}

              {ruleDraft.model === "tiered_threshold" && (
                <>
                  <div>
                    <label
                      htmlFor="ship-threshold"
                      className="mb-1 block text-xs font-medium text-slate-700"
                    >
                      Subtotal Threshold (€)
                    </label>
                    <input
                      id="ship-threshold"
                      name="threshold_eur"
                      type="number"
                      step="0.01"
                      min="0"
                      value={ruleDraft.threshold_eur ?? ""}
                      onChange={(e) =>
                        setRuleDraft({
                          ...ruleDraft,
                          threshold_eur: e.target.value === "" ? null : Number(e.target.value),
                        })
                      }
                      className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm tabular-nums"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="ship-above"
                      className="mb-1 block text-xs font-medium text-slate-700"
                    >
                      Rate At/Above Threshold (€)
                    </label>
                    <input
                      id="ship-above"
                      name="above_threshold_rate_eur"
                      type="number"
                      step="0.01"
                      min="0"
                      value={ruleDraft.above_threshold_rate_eur ?? ""}
                      onChange={(e) =>
                        setRuleDraft({
                          ...ruleDraft,
                          above_threshold_rate_eur:
                            e.target.value === "" ? null : Number(e.target.value),
                        })
                      }
                      className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm tabular-nums"
                    />
                  </div>
                </>
              )}

              <div>
                <label htmlFor="ship-bulky" className="mb-1 block text-xs font-medium text-slate-700">
                  Bulky Item Surcharge (€)
                </label>
                <input
                  id="ship-bulky"
                  name="bulky_surcharge_eur"
                  type="number"
                  step="0.01"
                  min="0"
                  required
                  value={ruleDraft.bulky_surcharge_eur}
                  onChange={(e) =>
                    setRuleDraft({
                      ...ruleDraft,
                      bulky_surcharge_eur: Number(e.target.value) || 0,
                    })
                  }
                  className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm tabular-nums"
                />
              </div>
            </div>

            <div>
              <label htmlFor="ship-notes" className="mb-1 block text-xs font-medium text-slate-700">
                Shipping Notes
              </label>
              <textarea
                id="ship-notes"
                name="notes"
                rows={2}
                value={ruleDraft.notes}
                onChange={(e) => setRuleDraft({ ...ruleDraft, notes: e.target.value })}
                className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-sm"
              />
            </div>

            <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50/70 p-3">
              <div className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                Browser Engine & Binary
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="browser-engine" className="mb-1 block text-xs font-medium text-slate-700">
                    Engine
                  </label>
                  <select
                    id="browser-engine"
                    name="browser_engine"
                    value={browserDraft.engine}
                    onChange={(e) =>
                      setBrowserDraft({
                        ...browserDraft,
                        engine: e.target.value as BrowserEngine,
                      })
                    }
                    className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-2 text-sm"
                  >
                    <option value="chromium">chromium</option>
                    <option value="firefox">firefox</option>
                    <option value="webkit">webkit</option>
                  </select>
                </div>

                <div>
                  <label htmlFor="browser-channel" className="mb-1 block text-xs font-medium text-slate-700">
                    Channel (optional)
                  </label>
                  <input
                    id="browser-channel"
                    name="browser_channel"
                    type="text"
                    placeholder="chrome, msedge, chrome-beta"
                    value={browserDraft.channel ?? ""}
                    onChange={(e) =>
                      setBrowserDraft({ ...browserDraft, channel: e.target.value })
                    }
                    className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-2 text-sm"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="browser-exec" className="mb-1 block text-xs font-medium text-slate-700">
                  Custom Executable Path (optional)
                </label>
                <input
                  id="browser-exec"
                  name="browser_executable_path"
                  type="text"
                  placeholder="/Applications/Firefox.app/Contents/MacOS/firefox"
                  value={browserDraft.executable_path ?? ""}
                  onChange={(e) =>
                    setBrowserDraft({ ...browserDraft, executable_path: e.target.value })
                  }
                  className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-2 text-sm font-mono text-xs"
                />
                <p className="mt-1 text-[11px] text-slate-500">
                  Overrides Channel when set. Each engine/binary uses its own isolated profile folder.
                </p>
              </div>

              <div className="flex items-center gap-2">
                <input
                  id="browser-headless"
                  name="browser_headless"
                  type="checkbox"
                  checked={browserDraft.headless}
                  onChange={(e) =>
                    setBrowserDraft({ ...browserDraft, headless: e.target.checked })
                  }
                  className="h-4 w-4 accent-emerald-600"
                />
                <label htmlFor="browser-headless" className="text-xs font-medium text-slate-800">
                  Run automated fetches headless
                </label>
              </div>
            </div>

            <div className="flex justify-end gap-2 border-t border-slate-200 pt-3">
              <button
                type="button"
                onClick={() => setEditingStore(null)}
                className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-md bg-emerald-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                {saving ? "Saving..." : "Save Store Rules"}
              </button>
            </div>
          </form>
        )}
      </ModalDialog>
    </section>
  );
}
