import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { pageNumber, isLatest } = require("../../pages/dashboard/js/util.js");

test("member numbering is global across pages", () => {
  assert.equal(pageNumber(1, 30, 0), 1);
  assert.equal(pageNumber(1, 30, 29), 30);
  assert.equal(pageNumber(2, 30, 0), 31);
  assert.equal(pageNumber(3, 20, 4), 45);
});

test("invalid pagination values are clamped", () => {
  assert.equal(pageNumber(0, 0, 0), 1);
  assert.equal(pageNumber("2", "10", "5"), 16);
});

test("stale group response is rejected", () => {
  assert.equal(isLatest(2, 2), true);
  assert.equal(isLatest(1, 2), false);
});
