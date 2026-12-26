import assert from "node:assert/strict";
import { test } from "node:test";
import { routeId } from "./routeId.ts";

test("removes the RSC navigation suffix from UUIDs only", () => {
  const id = "ba4765b8-5b7b-4da2-ae06-a18ddc87ad68";
  assert.equal(routeId(id + ".rsc"), id);
  assert.equal(routeId(id), id);
  assert.equal(routeId("invalid.rsc"), "invalid.rsc");
  assert.equal(routeId(id + ".rsc.extra"), id + ".rsc.extra");
});
