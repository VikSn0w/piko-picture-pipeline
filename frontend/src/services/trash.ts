import { api } from './api'

export type TrashItem = {
  job_id: string
  image: string
  deleted_at: number
  days_left: number
  prompt: string
  model: string | null
  width: number | null
  height: number | null
}

export const trashImageUrl = (item: Pick<TrashItem, 'job_id' | 'image'>) =>
  `/api/gallery/trash/image?${new URLSearchParams({ job_id: item.job_id, image: item.image })}`

/** The caller's restorable deleted images; entries of the wrong shape are dropped. */
export async function fetchTrash(signal: AbortSignal): Promise<{ retentionDays: number; items: TrashItem[] }> {
  const data: unknown = await api('gallery/trash', { signal })
  if (typeof data !== 'object' || data === null || !('items' in data) || !Array.isArray(data.items)) {
    throw new Error('Invalid trash response')
  }
  const retention = 'retention_days' in data && typeof data.retention_days === 'number' ? data.retention_days : 7
  const items = data.items.filter((item: unknown): item is TrashItem =>
    typeof item === 'object' && item !== null && 'job_id' in item && typeof item.job_id === 'string'
    && 'image' in item && typeof item.image === 'string')
  return { retentionDays: retention, items }
}

const post = (path: string, item: Pick<TrashItem, 'job_id' | 'image'>) => api(path, {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ job_id: item.job_id, image: item.image }),
})

export const restoreFromTrash = (item: Pick<TrashItem, 'job_id' | 'image'>) => post('gallery/trash/restore', item)
export const deleteForever = (item: Pick<TrashItem, 'job_id' | 'image'>) => post('gallery/trash/delete', item)
