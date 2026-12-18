import { api } from './api'
import { parseImport } from './importJobs'
import { randomSeed } from './seedMode'
import { defaultSettings } from '../types'
import type { PersonaKind } from './personas'

/** The blocks the assistant writes for a persona. A starting point: nothing is saved until the person presses Save. */
export type PersonaDraft = { name: string; age: number | null; identity: string; body: string; outfit: string; avoid: string }
export type Blocks = Pick<PersonaDraft, 'identity' | 'body' | 'outfit'>
export type Candidate = { id: string; seed: number }

export const CANDIDATES = 4
const MAX_PROMPT = 4000
const TAG_MODELS = ['pony', 'wai', 'lustify'] // SDXL: they want a negative prompt

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value)
const text = (value: unknown): string => (typeof value === 'string' ? value : '')

export async function draftPersona(idea: string, kind: PersonaKind): Promise<PersonaDraft> {
  const data: unknown = await api('assisted/persona-drafts', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ idea: idea.trim(), kind }),
  })
  if (!isRecord(data) || typeof data.name !== 'string') throw new Error('Invalid character sheet')
  return {
    name: data.name, age: typeof data.age === 'number' ? data.age : null,
    identity: text(data.identity), body: text(data.body), outfit: text(data.outfit), avoid: text(data.avoid),
  }
}

/** What the four candidate pictures show: the character alone, in full, on a plain background, so the look can be judged. */
export function candidatePrompt(kind: PersonaKind, blocks: Blocks): string {
  const description = [blocks.identity, blocks.body, blocks.outfit].map(b => b.trim()).filter(Boolean).join(', ')
  const framing = kind === 'person'
    ? 'Full-length photograph, standing, looking at the camera, plain light-grey studio background, soft even lighting.'
    : 'Full-body picture, centered, looking at the camera, plain soft background, soft even lighting.'
  return `${description}. ${framing}`
}

/** Queues four pictures with different seeds on the chosen model (its recommended parameters, as the JSON import does). */
export async function queueCandidates(model: string, kind: PersonaKind, blocks: Blocks): Promise<Candidate[]> {
  const prompt = candidatePrompt(kind, blocks)
  if (prompt.length > MAX_PROMPT) throw new Error(JSON.stringify({ detail: `The description is ${prompt.length} characters; the limit is ${MAX_PROMPT}.` }))
  const negative = TAG_MODELS.includes(model) ? defaultSettings.negative : ''
  const source = JSON.stringify({ seed: 'random', jobs: Array.from({ length: CANDIDATES }, () => ({ model, prompt, negative })) })
  const parsed = parseImport(source, null, randomSeed)
  const jobs = parsed.rows.flatMap(row => (row.job ? [{ ...row.job, seed: row.job.seed ?? randomSeed() }] : []))
  if (parsed.problem || jobs.length !== CANDIDATES) throw new Error(JSON.stringify({ detail: parsed.problem ?? parsed.rows.flatMap(r => r.errors).join('; ') }))
  const data: unknown = await api('generate/batch', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ jobs }),
  })
  const queued = isRecord(data) && Array.isArray(data.jobs) ? data.jobs : []
  const result = queued.flatMap((item: unknown): Candidate[] =>
    isRecord(item) && typeof item.id === 'string' && typeof item.seed === 'number' ? [{ id: item.id, seed: item.seed }] : [])
  if (result.length !== CANDIDATES) throw new Error('Invalid answer from the queue')
  return result
}
