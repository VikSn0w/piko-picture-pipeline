import { api } from './api'
import type { Settings } from '../types'

export type Recipe = { id: string; name: string; settings: Partial<Settings> }

export async function listRecipes(signal: AbortSignal): Promise<Recipe[]> {
  const data: unknown = await api('recipes', { signal })
  if (!Array.isArray(data)) throw new Error('Invalid recipe list')
  return data.flatMap((item: unknown): Recipe[] =>
    typeof item === 'object' && item !== null && 'id' in item && typeof item.id === 'string'
      && 'name' in item && typeof item.name === 'string' && 'settings' in item && typeof item.settings === 'object' && item.settings !== null
      ? [{ id: item.id, name: item.name, settings: item.settings as Partial<Settings> }] : [])
}

/** Saves (or, for the same name, updates) a recipe from the current settings. Seed and references are not stored. */
export async function saveRecipe(name: string, settings: Settings): Promise<void> {
  const { seed: _seed, batch: _batch, character: _character, edit: _edit, face: _face, ...rest } = settings
  await api('recipes', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, settings: rest }),
  })
}

export async function deleteRecipe(id: string): Promise<void> {
  await api(`recipes/${encodeURIComponent(id)}`, { method: 'DELETE' })
}
