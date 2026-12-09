export function formatEur(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  return new Intl.NumberFormat("en-IE", {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatShippingRuleShort(rule: {
  model: string;
  base_rate_eur: number;
  max_rate_eur?: number | null;
  threshold_eur?: number | null;
  above_threshold_rate_eur?: number | null;
  bulky_surcharge_eur: number;
}): string {
  if (rule.model === "weight_range") {
    const max = rule.max_rate_eur ?? rule.base_rate_eur;
    return `${formatEur(rule.base_rate_eur)}–${formatEur(max)} (est.)`;
  }
  if (rule.model === "tiered_threshold" && rule.threshold_eur != null) {
    const above = rule.above_threshold_rate_eur ?? rule.base_rate_eur;
    return `${formatEur(rule.base_rate_eur)} / ${formatEur(above)} ≥${formatEur(rule.threshold_eur)}`;
  }
  return `${formatEur(rule.base_rate_eur)} flat`;
}
