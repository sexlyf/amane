import assert from "node:assert/strict";
import { test } from "node:test";
import {
  fetchAllPaginatedIds,
  METADATA_NAVIGATION_PAGE_SIZE,
} from "../src/lib/media/paginated-ids.ts";

test("metadata navigation fetches every page without exceeding the API limit", async () => {
  const calls: { offset: number; limit: number }[] = [];
  const firstPage = Array.from({ length: METADATA_NAVIGATION_PAGE_SIZE }, (_, index) => ({
    id: index + 1,
  }));
  const result = await fetchAllPaginatedIds(async (offset, limit) => {
    calls.push({ offset, limit });
    return offset === 0
      ? { items: firstPage, total: 201 }
      : { items: [{ id: 201 }], total: 201 };
  });

  assert.deepEqual(calls, [
    { offset: 0, limit: 200 },
    { offset: 200, limit: 200 },
  ]);
  assert.equal(result.ids.length, 201);
  assert.equal(result.ids[0], 1);
  assert.equal(result.ids.at(-1), 201);
  assert.equal(result.total, 201);
});

test("metadata navigation stops when the endpoint returns an empty page", async () => {
  const result = await fetchAllPaginatedIds(async () => ({ items: [], total: 50 }));
  assert.deepEqual(result, { ids: [], total: 50 });
});
