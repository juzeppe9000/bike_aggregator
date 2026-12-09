export type ShippingModel = "flat_rate" | "tiered_threshold" | "weight_range" | "manual_override";

export interface ShippingRuleConfig {
  model: "flat_rate" | "tiered_threshold" | "weight_range";
  base_rate_eur: number;
  max_rate_eur: number | null;
  threshold_eur: number | null;
  above_threshold_rate_eur: number | null;
  bulky_surcharge_eur: number;
  notes: string;
}

export type BrowserEngine = "chromium" | "firefox" | "webkit";

export interface BrowserConfig {
  engine: BrowserEngine;
  channel: string | null;
  executable_path: string | null;
  headless: boolean;
}

export interface StoreRead {
  id: string;
  name: string;
  base_url: string;
  enabled: boolean;
  pt_confirmed: boolean;
  pt_confirmed_at: string | null;
  last_status: "unknown" | "ok" | "bot_blocked" | "error" | string;
  last_error: string | null;
  shipping_rules: ShippingRuleConfig;
  browser_config: BrowserConfig;
  manual_session_active: boolean;
}

export interface StorePatch {
  enabled?: boolean;
  shipping_rules?: ShippingRuleConfig;
  browser_config?: BrowserConfig;
}

export interface ManualSetupStartResponse {
  store_id: string;
  status: string;
  message: string;
  url: string;
}

export interface SearchResult {
  store_id: string;
  title: string;
  price_eur: number | null;
  in_stock: boolean | null;
  stock_text: string | null;
  product_url: string;
  image_url: string | null;
  variant_label: string | null;
  mpn: string | null;
  vat_included_pt: boolean;
}

export interface StoreSearchOutcome {
  store_id: string;
  store_name: string;
  status: "ok" | "bot_blocked" | "error" | "skipped" | string;
  cached: boolean;
  fetched_at: string | null;
  error: string | null;
  results: SearchResult[];
}

export interface UnifiedSearchResponse {
  query: string;
  stores: StoreSearchOutcome[];
}

export interface ProductVariant {
  label: string;
  price_eur: number | null;
  in_stock: boolean | null;
  stock_text: string | null;
  url: string | null;
  mpn: string | null;
}

export interface ProductSnapshot {
  store_id: string;
  product_url: string;
  title: string;
  price_eur: number | null;
  in_stock: boolean | null;
  stock_text: string | null;
  image_url: string | null;
  mpn: string | null;
  variant_label: string | null;
  variants: ProductVariant[];
  vat_included_pt: boolean;
  raw_vat_text: string | null;
  captured_at: string;
}

export type OfferStatus = "pinned" | "unavailable" | "skipped";

export interface SlotOfferRead {
  id: number;
  slot_id: number;
  store_id: string;
  status: OfferStatus;
  product_url: string | null;
  product_title: string | null;
  variant_label: string | null;
  mpn: string | null;
  unit_price_eur: number | null;
  in_stock: boolean | null;
  stock_text: string | null;
  image_url: string | null;
  vat_included_pt: boolean;
  last_checked_at: string | null;
}

export interface SlotOfferUpsert {
  status: OfferStatus;
  product_url?: string | null;
  product_title?: string | null;
  variant_label?: string | null;
  mpn?: string | null;
  unit_price_eur?: number | null;
  in_stock?: boolean | null;
  stock_text?: string | null;
  image_url?: string | null;
  vat_included_pt?: boolean;
}

export interface CartSlotRead {
  id: number;
  cart_id: number;
  label: string;
  mpn_or_query: string | null;
  quantity: number;
  is_bulky: boolean;
  sort_order: number;
  offers: SlotOfferRead[];
}

export interface ShippingOverrideRead {
  id: number;
  cart_id: number;
  store_id: string;
  override_shipping_eur: number | null;
  note: string | null;
}

export interface CartSummaryRead {
  id: number;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
  slot_count: number;
}

export interface CartDetailRead {
  id: number;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
  slots: CartSlotRead[];
  shipping_overrides: ShippingOverrideRead[];
}

export interface OfferRefreshResult {
  slot_id: number;
  offer_id: number;
  store_id: string;
  status: string;
  price_eur: number | null;
  in_stock: boolean | null;
  error: string | null;
  checked_at: string | null;
}

export interface CartRefreshResponse {
  cart_id: number;
  updated_count: number;
  blocked_count: number;
  error_count: number;
  results: OfferRefreshResult[];
}

export interface ShippingEstimate {
  store_id: string;
  cost_eur: number;
  min_cost_eur: number | null;
  max_cost_eur: number | null;
  is_estimated_range: boolean;
  is_bulky_applied: boolean;
  rule_model: string;
  notes: string;
}

export interface SingleStoreSummary {
  store_id: string;
  store_name: string;
  items_subtotal_eur: number;
  shipping: ShippingEstimate;
  shipping_is_override: boolean;
  turnkey_total_eur: number;
  matched_slot_ids: number[];
  missing_slot_ids: number[];
  out_of_stock_slot_ids: number[];
  is_complete: boolean;
}

export interface SplitAssignmentItem {
  slot_id: number;
  slot_label: string;
  store_id: string;
  quantity: number;
  is_bulky: boolean;
  unit_price_eur: number;
  line_total_eur: number;
  product_title: string | null;
  variant_label: string | null;
  product_url: string | null;
  in_stock: boolean | null;
}

export interface SplitStoreGroup {
  store_id: string;
  store_name: string;
  items_subtotal_eur: number;
  shipping: ShippingEstimate;
  shipping_is_override: boolean;
  store_total_eur: number;
  items: SplitAssignmentItem[];
}

export interface SplitPlanSummary {
  stores_used: string[];
  items_subtotal_eur: number;
  shipping_total_eur: number;
  turnkey_total_eur: number;
  has_estimated_shipping_range: boolean;
  shipping_min_total_eur: number;
  shipping_max_total_eur: number;
  store_groups: SplitStoreGroup[];
  assignments: SplitAssignmentItem[];
  savings_vs_best_single_store_eur: number | null;
  savings_pct: number | null;
}

export interface CartOptimizationResult {
  cart_id: number;
  max_stores: number | null;
  require_in_stock: boolean;
  active_slot_ids: number[];
  skipped_slot_ids: number[];
  unfulfillable_slot_ids: number[];
  single_store_options: SingleStoreSummary[];
  best_single_store: SingleStoreSummary | null;
  optimal_split: SplitPlanSummary | null;
}
