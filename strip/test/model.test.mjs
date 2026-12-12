import test from "node:test";
import assert from "node:assert/strict";
import * as model from "../mod/model.js";

test("model loads under node", () => {
  assert.equal(typeof model, "object");
});
