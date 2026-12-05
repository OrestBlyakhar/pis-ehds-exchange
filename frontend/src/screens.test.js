import assert from "node:assert/strict";
import test from "node:test";
import { screensFor } from "./screens.js";

test("роль відкриває лише свої екрани", () => {
  assert.deepEqual(screensFor("PAT"), ["consent", "audit"]);
  assert.deepEqual(screensFor("DOC"), ["doctor"]);
  assert.deepEqual(screensFor("RES"), ["research"]);
  assert.deepEqual(screensFor("DG"), ["audit"]);
  assert.deepEqual(screensFor("OTHER"), []);
});
