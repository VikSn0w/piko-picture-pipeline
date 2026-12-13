/** Parameters a checkpoint is meant to run with; mirrors backend `model_profiles.PROFILES`. */
export type CheckpointParams = { steps: number; cfg: number; sampler: string; scheduler: string }

/** Checkpoints the studio can render with; ids mirror backend `ModelId` / `config.MODELS`. */
export const CHECKPOINTS = [
  { id: 'pony', name: 'Pony Diffusion V6 XL', short: 'Pony XL',
    params: { steps: 25, cfg: 6, sampler: 'euler_ancestral', scheduler: 'normal' } },
  { id: 'wai', name: 'WAI Illustrious XL v17', short: 'WAI XL',
    params: { steps: 25, cfg: 6, sampler: 'euler_ancestral', scheduler: 'normal' } },
  { id: 'zimage', name: 'Z-Image Turbo', short: 'Z-Image',
    params: { steps: 8, cfg: 1, sampler: 'euler', scheduler: 'simple' } },
  { id: 'lustify', name: 'Lustify ZENITH v9', short: 'Lustify',
    params: { steps: 30, cfg: 3.5, sampler: 'dpmpp_2m_sde', scheduler: 'karras' } },
  { id: 'cyberpony', name: 'CyberRealistic Pony v18', short: 'CyberPony',
    params: { steps: 30, cfg: 5, sampler: 'dpmpp_sde', scheduler: 'karras' } },
  { id: 'lustify10', name: 'Lustify v10 (Krea 2)', short: 'Lustify 10',
    params: { steps: 8, cfg: 1, sampler: 'euler', scheduler: 'simple' } },
  { id: 'klein', name: 'FLUX.2 klein 9B', short: 'Klein 9B',
    params: { steps: 4, cfg: 1, sampler: 'euler', scheduler: 'simple' } },
] as const

export type CheckpointId = typeof CHECKPOINTS[number]['id']

export const isCheckpointId = (value: string): value is CheckpointId => CHECKPOINTS.some(c => c.id === value)

/** Names for model values that are not selectable checkpoints: removed ones (their jobs stay in the history)
 * and the stand-alone upscaler. */
const REMOVED: Record<string, { name: string; short: string }> = {
  upscale: { name: 'Upscaler (RealESRGAN)', short: 'Upscale' },
  realvis: { name: 'RealVisXL V5.0 (removed)', short: 'RealVis XL' },
  juggernaut: { name: 'Juggernaut XL v9 (removed)', short: 'Juggernaut XL' },
}

/** Display name for any model value, including removed ones and ones a newer server may add. */
export const checkpointName = (id: string) => CHECKPOINTS.find(c => c.id === id)?.name ?? REMOVED[id]?.name ?? id

/** Recommended parameters for a known checkpoint, or null for one this client does not know. */
export const checkpointParams = (id: string): CheckpointParams | null => CHECKPOINTS.find(c => c.id === id)?.params ?? null

/** Short display name for any model value, including ones a newer server may add. */
export const checkpointShort = (id: string) => CHECKPOINTS.find(c => c.id === id)?.short ?? REMOVED[id]?.short ?? id

/** Settings of an old job, made usable again: a checkpoint that no longer exists is swapped for the default one
 * (with its own recommended parameters). `from` names the replaced model, for a notice. */
export function reusableSettings<T extends { model: string; steps: number; cfg: number; sampler: string; scheduler: string }>(
  settings: T
): { settings: T; from: string | null } {
  if (isCheckpointId(settings.model)) return { settings, from: null }
  const fallback = CHECKPOINTS.find(c => c.id === 'lustify10') ?? CHECKPOINTS[0]
  return { settings: { ...settings, model: fallback.id, ...fallback.params }, from: checkpointShort(settings.model) }
}
