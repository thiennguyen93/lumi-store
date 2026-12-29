// node --test "test/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";

import { newestFirst, useOne } from "../ui/used.js";

const order = (used) => used.map((one) => one.emoji).join("");
const three = [{ emoji: "😀", weight: 9, at: 30 }, { emoji: "😇", weight: 1, at: 20 }, { emoji: "😁", weight: 4, at: 10 }];

test("the one just used comes first, and the others keep their order", () => {
  assert.equal(order(useOne(three, "😇", 40)), "😇😀😁");
  assert.equal(order(useOne(three, "🎉", 40)), "🎉😀😇😁");
});

test("used again, it stays first, once", () => {
  const again = useOne(useOne(three, "😇", 40), "😇", 41);
  assert.equal(order(again), "😇😀😁");
  assert.deepEqual(again[0], { emoji: "😇", weight: 3, at: 41 });
});

test("a clock set back does not put it behind", () => {
  assert.equal(order(newestFirst(useOne(three, "😁", 5))), "😁😀😇");
});

test("a list from before, by how much each is used, is put newest first", () => {
  assert.equal(order(newestFirst([three[2], three[0], three[1]])), "😀😇😁");
});
