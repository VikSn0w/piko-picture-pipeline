export type GPU = {
  online: boolean
  name?: string
  temperature?: number
  power?: number
  utilization?: number
  memory_used?: number
  memory_total?: number
}

export type Settings = {
  model: string
  prompt: string
  negative: string
  width: number
  height: number
  steps: number
  cfg: number
  sampler: string
  scheduler: string
  seed: number | null
  batch: number
  /** Absent on jobs saved before these options existed. */
  clip_skip?: 1 | 2 | null
  loras?: LoraSetting[]
  hires?: HiresSetting | null
  /** Detail pass: [x, y, width, height] of each area repainted at working resolution (revisions only). */
  detail_boxes?: number[][]
  /** Klein only: id of a stored reference image of the person to keep ("The same woman…"). */
  character?: string | null
  /** Edit mode: `character` is the photo that was changed (Edit page). */
  edit?: boolean
  /** Video jobs (kind "video"): length in seconds, frames per second and quality. */
  seconds?: number
  fps?: number
  quality?: 'standard' | 'high' | 'max'
  /** A saved persona (fictional adult): `{identity}` and `{body}` in the prompt are replaced when the job is queued. */
  persona?: string | null
  /** Jobs made with a persona: the prompt as written, placeholders included (`prompt` holds the expanded text). */
  scene?: string
  /** Edit mode: a close-up of the face that was kept. */
  face?: string | null
}

export type LoraSetting = { name: string; weight: number }
export type HiresSetting = { scale: number; denoise: number }

export type GalleryMeta = {
  rating: number
  hidden: boolean
  deleted: boolean
  note: string
}

export type Progress = {
  value?: number
  max?: number
  percent: number | null
  phase: string
  eta_seconds?: number | null
  iterations_per_second?: number | null
}

export type Job = {
  id: string
  created: number
  settings: Settings
  state: string
  images: string[]
  error?: string
  elapsed_seconds?: number | null
  duration_seconds?: number | null
  gallery_meta?: Record<string, GalleryMeta>
  progress?: Progress
  kind?: string
  scale?: number
  source_image?: string | null
  parent_job_id?: string | null
  /** Jobs queued together share it; a plain single generation has none. */
  batch_id?: string | null
  /** Automatic tags (`namespace:value`), derived by the server from the settings and the prompt. */
  tags?: string[]
}

export type BatchProgress = {
  id: string
  total: number
  completed: number
  finished: number
  failed: number
  remaining_seconds?: number | null
} | null

export const defaultSettings: Settings = {
  model: 'pony',
  prompt: '',
  negative: 'blurry, low quality, watermark',
  width: 1024,
  height: 1024,
  steps: 25,
  cfg: 6,
  sampler: 'euler',
  scheduler: 'normal',
  seed: null,
  batch: 1
}

export function formatTime(seconds?: number | null) {
  if (seconds == null || !Number.isFinite(seconds)) {
    return '—'
  }

  if (seconds < 60) {
    return `${seconds.toFixed(1)} s`
  }

  const total = Math.round(seconds)

  return `${Math.floor(total / 60)}m ${total % 60}s`
}
