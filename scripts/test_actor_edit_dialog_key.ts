import assert from "node:assert/strict";
import { test } from "node:test";
import { actorEditDialogFormKey } from "../web/src/lib/actors/actor-edit-dialog-key.ts";

test("closed actor editor resets when the actor changes", () => {
  assert.notEqual(actorEditDialogFormKey(101, false), actorEditDialogFormKey(102, false));
});

test("opening and closing the editor resets the draft", () => {
  assert.notEqual(actorEditDialogFormKey(101, false), actorEditDialogFormKey(101, true));
});

test("the reset key remains stable for the same actor and visibility", () => {
  assert.equal(actorEditDialogFormKey(101, false), actorEditDialogFormKey(101, false));
});
