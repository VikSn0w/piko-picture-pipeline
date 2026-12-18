import { api } from './api'

/**
 * A saved character: text blocks that `{identity}`, `{body}` and `{outfit}` stand for in a prompt.
 * `person` is a fictional adult (age 18 or more); `character` is a non-human one (animal, mascot, creature) and has no age.
 */
export type PersonaKind = 'person' | 'character'
export type Persona = {
  id: string; name: string; kind: PersonaKind; age: number | null; identity: string; body: string; outfit: string; avoid: string
  reference_id: string | null; seeds: number[]
}
export type PersonaInput = Omit<Persona, 'id'>

export const PLACEHOLDERS = ['{identity}', '{body}', '{outfit}'] as const

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value)
const text = (value: unknown): string => (typeof value === 'string' ? value : '')

function toPersona(item: unknown): Persona[] {
  if (!isRecord(item) || typeof item.id !== 'string' || typeof item.name !== 'string') return []
  const kind: PersonaKind = item.kind === 'character' ? 'character' : 'person'
  return [{
    id: item.id, name: item.name, kind, age: typeof item.age === 'number' ? item.age : null,
    identity: text(item.identity), body: text(item.body), outfit: text(item.outfit), avoid: text(item.avoid),
    reference_id: typeof item.reference_id === 'string' ? item.reference_id : null,
    seeds: Array.isArray(item.seeds) ? item.seeds.filter((s): s is number => typeof s === 'number') : [],
  }]
}

export async function listPersonas(signal?: AbortSignal): Promise<Persona[]> {
  const data: unknown = await api('personas', { signal })
  if (!Array.isArray(data)) throw new Error('Invalid persona list')
  return data.flatMap(toPersona)
}

async function send(path: string, method: 'POST' | 'PUT', input: PersonaInput): Promise<Persona | null> {
  const data: unknown = await api(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) })
  return toPersona(data)[0] ?? null
}

export const createPersona = (input: PersonaInput) => send('personas', 'POST', input)
export const updatePersona = (id: string, input: PersonaInput) => send(`personas/${encodeURIComponent(id)}`, 'PUT', input)
export const deletePersona = (id: string) => api(`personas/${encodeURIComponent(id)}`, { method: 'DELETE' })

/** Looks a persona up by id or by name (case-insensitive), as the JSON import allows both. */
export const findPersona = (personas: readonly Persona[], key: string): Persona | undefined =>
  personas.find(p => p.id === key) ?? personas.find(p => p.name.toLowerCase() === key.trim().toLowerCase())

export const personaLabel = (p: Persona): string => (p.age !== null ? `${p.name} · ${p.age}` : p.name)
