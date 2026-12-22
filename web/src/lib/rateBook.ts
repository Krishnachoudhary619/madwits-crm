export type RateBook = "INHOUSE" | "OUTSOURCE";

export type RateRow = {
  id: string;
  book: RateBook;
  product: string;
  description: string;
  supplier: string;
  quantity: string;
  purchase_rate: string;
  selling_rate: string;
  rate_date: string;
  created_at?: string | null;
};

export function normalizeRateQuery(value: string): string {
  return String(value ?? "")
    .toLowerCase()
    .replace(/\b(phamplets?|pamplates?|pamphlets?)\b/g, "pamphlet")
    .replace(/\b(o\s*\/\s*s|o\s*\.\s*s|one side|single side)\b/g, "oneside")
    .replace(/\b(b\s*\/\s*s|b\s*\.\s*s|both sides?|double side)\b/g, "bothside")
    .replace(/(\d)\s*gsm\b/g, "$1 gsm")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

export function rateMatches(row: RateRow, query: string): boolean {
  const text = normalizeRateQuery([row.product, row.description, row.supplier, row.quantity].join(" "));
  return normalizeRateQuery(query).split(/\s+/).filter(Boolean).every((term) => text.includes(term));
}
