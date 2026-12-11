/** Collect IDs from a paginated endpoint without exceeding its per-request limit. */
export const METADATA_NAVIGATION_PAGE_SIZE = 200;

export async function fetchAllPaginatedIds<T extends { id: number }>(
  fetchPage: (offset: number, limit: number) => Promise<{ items: T[]; total: number }>,
  pageSize = METADATA_NAVIGATION_PAGE_SIZE,
): Promise<{ ids: number[]; total: number }> {
  const ids: number[] = [];
  let offset = 0;
  let total = 0;
  do {
    const page = await fetchPage(offset, pageSize);
    total = page.total;
    if (page.items.length === 0) break;
    ids.push(...page.items.map((item) => item.id));
    offset = ids.length;
  } while (offset < total);
  return { ids, total };
}
