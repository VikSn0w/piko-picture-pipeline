export type BulkAction = 'hide' | 'show' | 'delete'
export type BulkItem = { job_id: string; image: string; error?: unknown }

/** The `done` or `failed` list of a POST /api/gallery/bulk answer; entries of the wrong shape are dropped. */
export function bulkList(result: unknown, key: 'done' | 'failed'): BulkItem[] {
  if (result === null || typeof result !== 'object') return []
  const list: unknown = (result as Record<string, unknown>)[key]
  if (!Array.isArray(list)) return []
  return list.filter((item): item is BulkItem =>
    item !== null && typeof item === 'object'
    && typeof (item as BulkItem).job_id === 'string' && typeof (item as BulkItem).image === 'string')
}
