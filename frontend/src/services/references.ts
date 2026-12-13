import { api } from './api'

export type Reference = { id: string; width: number; height: number }

const MAX_UPLOAD_BYTES = 10 * 1024 * 1024
export const REFERENCE_DENOISE = { min: 0.2, max: 0.9, default: 0.6 }

export const referenceImageUrl = (id: string) => `/api/references/${encodeURIComponent(id)}/image`

/** Reference id behind a job's `source_image` ("ref:<uuid>"), or null for normal outputs. */
export const referenceIdOf = (source?: string | null) =>
  source?.startsWith('ref:') ? source.slice('ref:'.length) : null

function toBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '')
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(blob)
  })
}

export async function uploadReference(blob: Blob): Promise<Reference> {
  if (blob.size > MAX_UPLOAD_BYTES) throw new Error(JSON.stringify({ detail: 'Image is larger than 10 MB' }))
  const data: unknown = await api('references', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ image: await toBase64(blob) }),
  })
  if (typeof data === 'object' && data !== null && 'id' in data && typeof data.id === 'string'
    && 'width' in data && typeof data.width === 'number' && 'height' in data && typeof data.height === 'number') {
    return { id: data.id, width: data.width, height: data.height }
  }
  throw new Error('Invalid reference response')
}

export type StoredReference = Reference & { created: number; in_use: boolean }

export async function listReferences(signal: AbortSignal): Promise<StoredReference[]> {
  const data: unknown = await api('references', { signal })
  if (!Array.isArray(data)) throw new Error('Invalid reference list')
  return data.flatMap((item: unknown): StoredReference[] =>
    typeof item === 'object' && item !== null && 'id' in item && typeof item.id === 'string'
      && 'width' in item && typeof item.width === 'number' && 'height' in item && typeof item.height === 'number'
      && 'created' in item && typeof item.created === 'number' && 'in_use' in item && typeof item.in_use === 'boolean'
      ? [{ id: item.id, width: item.width, height: item.height, created: item.created, in_use: item.in_use }] : [])
}

export async function removeReference(id: string): Promise<void> {
  await api(`references/${encodeURIComponent(id)}`, { method: 'DELETE' })
}
