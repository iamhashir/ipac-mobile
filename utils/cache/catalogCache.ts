/**
 * catalogCache — in-memory stale-while-revalidate cache for the catalog browser's
 * item list (CatalogBrowserModal).
 *
 * The modal re-fetches the catalog on every open (packers open it constantly when
 * adding items). This lets the list paint instantly on reopen while a background
 * revalidate keeps it fresh. Keyed by the load params (client / order / box-mode /
 * destination / search). Memory-only; bounded by the distinct param combinations
 * used in a session.
 */

export interface CatalogCacheEntry {
  items: unknown[];
  hiddenPackedCount: number;
}

const cache = new Map<string, CatalogCacheEntry>();

export const getCatalogCache = (key: string): CatalogCacheEntry | undefined =>
  cache.get(key);

export const setCatalogCache = (key: string, entry: CatalogCacheEntry): void => {
  cache.set(key, entry);
  if (cache.size > 200) {
    const oldest = cache.keys().next().value;
    if (oldest !== undefined) cache.delete(oldest);
  }
};

/** Invalidate every search for an order after a confirmed mutation. */
export const clearCatalogCacheForOrder = (orderId: string): void => {
  for (const key of cache.keys()) if (key.split('|')[1] === orderId) cache.delete(key);
};
