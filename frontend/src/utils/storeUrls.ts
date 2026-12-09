export function buildStoreSearchUrl(storeId: string, query: string): string {
  const trimmed = query.trim();
  const q = encodeURIComponent(trimmed);
  switch (storeId) {
    case "bike24":
      return `https://www.bike24.com/search-result?searchTerm=${q}`;
    case "bike_discount":
      return `https://www.bike-discount.de/en/search?search=${q}`;
    case "bike_components":
      return `https://www.bike-components.com/en-eu/search?filters[term]=${q}`;
    case "bikeinn":
    default: {
      if (!trimmed) return "https://www.tradeinn.com/bikeinn/en";
      const qs = new URLSearchParams({ query: trimmed }).toString();
      return `https://www.tradeinn.com/bikeinn/en?${qs}`;
    }
  }
}
