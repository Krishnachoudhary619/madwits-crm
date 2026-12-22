import assert from "node:assert/strict";
import { test } from "node:test";
import { rateMatches, type RateRow } from "./rateBook.ts";

const row: RateRow = {
  id: "1",
  book: "OUTSOURCE",
  product: "Pamphlet",
  description: "A4, 100 GSM, Both Side, GST Included",
  supplier: "Gogari",
  quantity: "1000",
  purchase_rate: "2800",
  selling_rate: "5500",
  rate_date: "2026-12-09",
};

test("rate book search matches spelling and spec fragments", () => {
  assert.equal(rateMatches(row, "pamphlet"), true);
  assert.equal(rateMatches(row, "phamplet"), true);
  assert.equal(rateMatches(row, "A4 100 GSM"), true);
  assert.equal(rateMatches(row, "b/s"), true);
  assert.equal(rateMatches(row, "Gogari 1000"), true);
  assert.equal(rateMatches(row, "visiting card"), false);
});
