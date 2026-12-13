import { api } from './api'
import type { LoraSetting } from '../types'

export const EDIT_EXAMPLES = [
  'Change the jacket to a red leather jacket',
  'Make it nighttime, city lights in the background',
  'Replace the background with a sunny beach',
  'Make the hair long and blonde',
  'Turn it into a black and white film photo',
] as const

/** Queues the edit; one job per variation (separate seeds). Resolves with the new job ids. */
export async function requestEdit(
  referenceId: string, prompt: string, variations: number, loras: LoraSetting[], faceId: string | null = null, autofix = false,
): Promise<string[]> {
  const data: unknown = await api('edit', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      reference_id: referenceId, prompt, variations, ...(loras.length ? { loras } : {}),
      ...(faceId ? { face_reference_id: faceId } : {}),
      ...(autofix ? { autofix: true } : {}),
    }),
  })
  if (Array.isArray(data)) {
    const ids = data.flatMap((item: unknown) =>
      typeof item === 'object' && item !== null && 'id' in item && typeof item.id === 'string' ? [item.id] : [])
    if (ids.length) return ids
  }
  throw new Error('Invalid edit response')
}
