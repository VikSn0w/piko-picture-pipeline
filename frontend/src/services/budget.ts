/** Mirrors backend MAX_JOB_PIXELS (final width x height x batch, hires pass included), measured on the RTX 4090. */
export const MAX_JOB_PIXELS = 4 * 2048 * 1024
export const MAX_BATCH = 4

/** Final pixels of the job: the backend rounds the hires size down per image, then multiplies by the batch. */
export const jobPixels = (width: number, height: number, batch: number, scale = 1) =>
  Math.floor(width * height * scale * scale) * batch

export const megapixels = (width: number, height: number, batch: number, scale = 1) =>
  jobPixels(width, height, batch, scale) / 1e6

/** Largest batch that fits the job budget for this size (at least 1). */
export function maxBatch(width: number, height: number, scale = 1): number {
  return Math.max(1, Math.min(MAX_BATCH, Math.floor(MAX_JOB_PIXELS / Math.floor(width * height * scale * scale))))
}
