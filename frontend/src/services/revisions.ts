import { api } from './api'
import type { Job } from '../types'

export type RevisionMode = 'img2img' | 'inpaint'

export type RevisionRequest = {
  image: string
  mode: RevisionMode
  prompt?: string
  negative?: string
  denoise: number
  mask?: string
  mask_feather?: number
  mask_grow?: number
  /** Inpaint only: repaint each masked area at working resolution (crop, enlarge, repaint, paste back). */
  detail?: boolean
}

export const REVISION_KINDS: readonly string[] = ['img2img', 'inpaint']

export const isRevision = (job: Job) => REVISION_KINDS.includes(job.kind ?? '')

export async function requestRevision(jobId: string, body: RevisionRequest): Promise<{ id: string; seed: number }> {
  const data: unknown = await api(`generations/${encodeURIComponent(jobId)}/revise`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (typeof data === 'object' && data !== null && 'id' in data && typeof data.id === 'string'
    && 'seed' in data && typeof data.seed === 'number') {
    return { id: data.id, seed: data.seed }
  }
  throw new Error('Invalid revision response')
}

export type RevisionTree = { root: string; items: Job[] }

export async function revisionTree(jobId: string, signal: AbortSignal): Promise<RevisionTree> {
  const data: unknown = await api(`generations/${encodeURIComponent(jobId)}/revisions`, { signal })
  if (typeof data === 'object' && data !== null && 'root' in data && typeof data.root === 'string'
    && 'items' in data && Array.isArray(data.items)) {
    const items = data.items.filter((j: unknown): j is Job => typeof j === 'object' && j !== null
      && 'id' in j && typeof j.id === 'string' && 'images' in j && Array.isArray(j.images))
    return { root: data.root, items }
  }
  throw new Error('Invalid revision tree')
}

/** Message from an API error body (FastAPI `detail`), or a fallback. */
export function apiErrorMessage(error: unknown, fallback: string): string {
  try {
    const body: unknown = error instanceof Error ? JSON.parse(error.message) : null
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = body.detail
      if (typeof detail === 'string' && detail.length <= 300) return detail
      // Pydantic validation errors: [{msg: "..."}]
      if (Array.isArray(detail) && typeof detail[0]?.msg === 'string') return detail[0].msg
    }
  } catch {
    // Not a JSON error body.
  }
  return fallback
}
