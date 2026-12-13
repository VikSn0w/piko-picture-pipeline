import { api } from './api'

/** Same ceiling as the server: the upscaler always works at 4x and its result may not pass 32 MP. */
export const UPSCALE_MAX_PIXELS = 33_554_432 / 16
export const UPSCALE_MIN_SIDE = 16
export const UPSCALE_MAX_FILES = 8
export const UPSCALE_MAX_BYTES = 10 * 1024 * 1024
export type UpscaleScale = 2 | 4
/** Add detail repaints the result in tiles; the server refuses results above 16 MP (mirrors services/tiles.py). */
export const REFINE_MAX_PIXELS = 4096 * 4096
export const REFINE_STRENGTH = { min: 0.15, max: 0.5, initial: 0.25 }

/** Why Add detail cannot be used for this image at this scale, or null. */
export function refineProblem(size: { width: number; height: number } | null, scale: UpscaleScale): string | null {
  if (!size || size.width * size.height * scale * scale <= REFINE_MAX_PIXELS) return null
  return `Add detail is limited to ${(REFINE_MAX_PIXELS / 1e6).toFixed(1)} MP results: use 2× or turn it off`
}

const TYPES = ['image/png', 'image/jpeg', 'image/webp']

/** A reason this file cannot be upscaled, or null. `size` is the displayed (orientation-corrected) size. */
export function upscaleProblem(file: File, size: { width: number; height: number } | null): string | null {
  if (!TYPES.includes(file.type)) return 'Only PNG, JPEG and WebP images'
  if (file.size > UPSCALE_MAX_BYTES) return 'The file is larger than 10 MB'
  if (!size) return 'This image cannot be read'
  if (Math.min(size.width, size.height) < UPSCALE_MIN_SIDE) return `Too small: each side needs at least ${UPSCALE_MIN_SIDE} px`
  if (size.width * size.height > UPSCALE_MAX_PIXELS)
    return `Too large: ${(size.width * size.height / 1e6).toFixed(1)} MP, the limit is ${(UPSCALE_MAX_PIXELS / 1e6).toFixed(1)} MP`
  return null
}

export async function readSize(file: File): Promise<{ width: number; height: number } | null> {
  try {
    const bitmap = await createImageBitmap(file)  // applies the EXIF orientation, like the server does
    const size = { width: bitmap.width, height: bitmap.height }
    bitmap.close()
    return size
  } catch {
    return null
  }
}

/** A small preview as a data: URL (the page's CSP allows data: images but not blob: ones), or null if the file cannot be decoded. */
export async function previewOf(file: File, side = 88): Promise<string | null> {
  try {
    const bitmap = await createImageBitmap(file)
    const k = Math.min(1, side / Math.max(bitmap.width, bitmap.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(bitmap.width * k))
    canvas.height = Math.max(1, Math.round(bitmap.height * k))
    canvas.getContext('2d')?.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    bitmap.close()
    return canvas.toDataURL('image/jpeg', 0.8)
  } catch {
    return null
  }
}

function toBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '')
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(blob)
  })
}

/** Queues one image for the upscaler (POST /api/upscale); resolves with the id of the new job. */
export async function upscaleFile(file: File, scale: UpscaleScale, strength?: number): Promise<string> {
  const data: unknown = await api('upscale', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      image: await toBase64(file), scale, name: file.name.slice(0, 80),
      ...(strength !== undefined ? { refine: true, refine_strength: strength } : {}),
    }),
  })
  if (typeof data === 'object' && data !== null && 'id' in data && typeof data.id === 'string') return data.id
  throw new Error('Invalid upscale response')
}
