import { CHECKPOINTS, checkpointParams } from './checkpoints'
import { findPersona, PLACEHOLDERS, type Persona } from './personas'
import type { LoraSetting, HiresSetting } from '../types'

/** Most jobs one import may queue: the same limit as the server's batch endpoint. */
export const IMPORT_MAX_JOBS = 100

const SAMPLERS = ['euler', 'euler_ancestral', 'dpmpp_2m', 'dpmpp_2m_sde', 'dpmpp_sde', 'res_multistep']
const SCHEDULERS = ['normal', 'karras', 'simple', 'sgm_uniform']
const FIELDS = ['model', 'prompt', 'negative', 'width', 'height', 'steps', 'cfg', 'sampler', 'scheduler', 'seed', 'clip_skip', 'loras', 'hires', 'persona']
const PORTRAIT_MODELS = ['zimage', 'lustify10', 'klein']

export type ImportJob = {
  model: string; prompt: string; negative: string; width: number; height: number; steps: number; cfg: number
  sampler: string; scheduler: string; seed: number | null; batch: 1
  clip_skip?: 1 | 2 | null; loras?: LoraSetting[]; hires?: HiresSetting | null; persona?: string
}
export type SeedMode = 'random' | 'same'
export type ImportRow = { index: number; job: ImportJob | null; errors: string[] }
export type ImportResult = { seedMode: SeedMode; sharedSeed: number | null; rows: ImportRow[]; problem: string | null }

export const IMPORT_EXAMPLE = JSON.stringify({
  seed: 'same',
  jobs: [
    { model: 'lustify10', prompt: 'A candid photo of a woman at a flower market, morning light', negative: '' },
    { model: 'wai', prompt: 'An illustration of a lighthouse in a storm', steps: 25, cfg: 6, width: 832, height: 1216 },
  ],
}, null, 2)

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value)

function integer(value: unknown, name: string, min: number, max: number, errors: string[], step = 1): number | undefined {
  if (value === undefined) return undefined
  if (typeof value !== 'number' || !Number.isInteger(value) || value < min || value > max || value % step !== 0) {
    errors.push(`${name}: a whole number from ${min} to ${max}${step > 1 ? `, multiple of ${step}` : ''}`)
    return undefined
  }
  return value
}

function parseJob(raw: unknown, index: number, knownLoras: ReadonlySet<string> | null, personas: readonly Persona[], defaultPersona: string | null): ImportRow {
  const errors: string[] = []
  if (!isRecord(raw)) return { index, job: null, errors: ['not an object'] }
  const unknownKeys = Object.keys(raw).filter(key => !FIELDS.includes(key))
  if (unknownKeys.length) errors.push(`unknown field${unknownKeys.length > 1 ? 's' : ''}: ${unknownKeys.join(', ')}`)

  const model = raw.model === undefined ? 'lustify10' : raw.model
  if (typeof model !== 'string' || !CHECKPOINTS.some(c => c.id === model)) {
    errors.push(`model: one of ${CHECKPOINTS.map(c => c.id).join(', ')}`)
    return { index, job: null, errors }
  }
  const prompt = typeof raw.prompt === 'string' ? raw.prompt.trim() : ''
  if (!prompt || prompt.length > 4000) errors.push('prompt: required, up to 4000 characters')
  if (raw.negative !== undefined && (typeof raw.negative !== 'string' || raw.negative.length > 4000)) errors.push('negative: text up to 4000 characters')

  const params = checkpointParams(model)
  const portrait = PORTRAIT_MODELS.includes(model)
  const steps = integer(raw.steps, 'steps', 1, 100, errors) ?? params?.steps ?? 25
  const width = integer(raw.width, 'width', 512, 2048, errors, 8) ?? (portrait ? 1024 : 832)
  const height = integer(raw.height, 'height', 512, 2048, errors, 8) ?? (portrait ? 1536 : 1216)
  const seed = integer(raw.seed, 'seed', 0, 2147483647, errors) ?? null
  let cfg = params?.cfg ?? 6
  if (raw.cfg !== undefined) {
    if (typeof raw.cfg !== 'number' || raw.cfg < 1 || raw.cfg > 20) errors.push('cfg: a number from 1 to 20')
    else cfg = raw.cfg
  }
  let sampler = params?.sampler ?? 'euler'
  if (raw.sampler !== undefined) {
    if (typeof raw.sampler !== 'string' || !SAMPLERS.includes(raw.sampler)) errors.push(`sampler: one of ${SAMPLERS.join(', ')}`)
    else sampler = raw.sampler
  }
  let scheduler = params?.scheduler ?? 'normal'
  if (raw.scheduler !== undefined) {
    if (typeof raw.scheduler !== 'string' || !SCHEDULERS.includes(raw.scheduler)) errors.push(`scheduler: one of ${SCHEDULERS.join(', ')}`)
    else scheduler = raw.scheduler
  }
  let clipSkip: 1 | 2 | null | undefined
  if (raw.clip_skip !== undefined) {
    if (raw.clip_skip === 1 || raw.clip_skip === 2 || raw.clip_skip === null) clipSkip = raw.clip_skip
    else errors.push('clip_skip: 1, 2 or null')
  }
  let loras: LoraSetting[] | undefined
  if (raw.loras !== undefined) {
    if (!Array.isArray(raw.loras) || raw.loras.length > 4) errors.push('loras: a list of up to 4 items')
    else {
      loras = []
      for (const item of raw.loras) {
        if (!isRecord(item) || typeof item.name !== 'string' || (item.weight !== undefined && (typeof item.weight !== 'number' || item.weight < -2 || item.weight > 2))) {
          errors.push('loras: each item needs "name" and, optionally, a "weight" from -2 to 2')
          break
        }
        if (knownLoras && !knownLoras.has(item.name)) errors.push(`loras: ${item.name} is not installed`)
        loras.push({ name: item.name, weight: typeof item.weight === 'number' ? item.weight : 1 })
      }
    }
  }
  let hires: HiresSetting | null | undefined
  if (raw.hires !== undefined) {
    if (raw.hires === null) hires = null
    else if (isRecord(raw.hires) && typeof raw.hires.scale === 'number' && typeof raw.hires.denoise === 'number'
      && raw.hires.scale >= 1.25 && raw.hires.scale <= 2 && raw.hires.denoise >= 0.2 && raw.hires.denoise <= 0.7) {
      hires = { scale: raw.hires.scale, denoise: raw.hires.denoise }
    } else errors.push('hires: null or {"scale": 1.25-2, "denoise": 0.2-0.7}')
  }
  let persona: string | undefined
  const personaKey = raw.persona === undefined ? defaultPersona : raw.persona
  const usesPlaceholder = PLACEHOLDERS.some(p => prompt.includes(p))
  if (personaKey !== null) {
    if (typeof personaKey !== 'string') errors.push('persona: a name or an id')
    else {
      const found = findPersona(personas, personaKey)
      if (!found) errors.push(`persona: "${personaKey}" does not exist`)
      else if (!usesPlaceholder) errors.push('persona: the prompt needs {identity}, {body} or {outfit}')
      else persona = found.id
    }
  } else if (usesPlaceholder) errors.push('the prompt uses {identity}, {body} or {outfit}: add a persona')
  if (errors.length) return { index, job: null, errors }
  const job: ImportJob = {
    model, prompt, negative: typeof raw.negative === 'string' ? raw.negative : '', width, height, steps, cfg, sampler, scheduler, seed, batch: 1,
    ...(clipSkip !== undefined ? { clip_skip: clipSkip } : {}), ...(loras ? { loras } : {}), ...(hires !== undefined ? { hires } : {}), ...(persona ? { persona } : {}),
  }
  return { index, job, errors }
}

/**
 * Reads the pasted text. Either a plain list of jobs, or `{ "seed": "random" | "same", "seed_value": 123, "jobs": [...] }`.
 * "random" (default): every job without its own seed gets a different random one. "same": every job uses one seed
 * (`seed_value`, else a random one), which makes the results comparable. "persona" (a saved character's name or id) can sit at the top
 * for every job or in a job; the prompt then says `{identity}` / `{body}` / `{outfit}` where the character goes. Missing fields take the model's recommended values.
 */
export function parseImport(text: string, knownLoras: ReadonlySet<string> | null, drawSeed: () => number, personas: readonly Persona[] = []): ImportResult {
  const empty: ImportResult = { seedMode: 'random', sharedSeed: null, rows: [], problem: null }
  if (!text.trim()) return empty
  let data: unknown
  try { data = JSON.parse(text) } catch (reason) {
    return { ...empty, problem: `Not valid JSON: ${reason instanceof Error ? reason.message : 'syntax error'}` }
  }
  let list: unknown = data
  let seedMode: SeedMode = 'random'
  let sharedSeed: number | null = null
  let defaultPersona: string | null = null
  if (isRecord(data)) {
    list = data.jobs
    const unknownKeys = Object.keys(data).filter(key => !['seed', 'seed_value', 'jobs', 'persona'].includes(key))
    if (unknownKeys.length) return { ...empty, problem: `Unknown field at the top: ${unknownKeys.join(', ')}` }
    if (data.seed !== undefined) {
      if (data.seed === 'random' || data.seed === 'randomic') seedMode = 'random'
      else if (data.seed === 'same') seedMode = 'same'
      else return { ...empty, problem: 'seed (top): "random" or "same"' }
    }
    if (data.persona !== undefined) {
      if (typeof data.persona !== 'string') return { ...empty, problem: 'persona (top): a name or an id' }
      defaultPersona = data.persona
    }
    if (data.seed_value !== undefined) {
      if (typeof data.seed_value !== 'number' || !Number.isInteger(data.seed_value) || data.seed_value < 0 || data.seed_value > 2147483647) {
        return { ...empty, problem: 'seed_value: a whole number from 0 to 2147483647' }
      }
      sharedSeed = data.seed_value
    }
  }
  if (!Array.isArray(list) || !list.length) return { ...empty, problem: 'Expected a non-empty list of jobs (or {"jobs": [...]})' }
  if (list.length > IMPORT_MAX_JOBS) return { ...empty, problem: `At most ${IMPORT_MAX_JOBS} jobs per import (found ${list.length})` }
  if (seedMode === 'same') sharedSeed ??= drawSeed()
  const rows = list.map((item, index) => parseJob(item, index, knownLoras, personas, defaultPersona))
  if (seedMode === 'same') for (const row of rows) if (row.job) row.job.seed = sharedSeed
  return { seedMode, sharedSeed: seedMode === 'same' ? sharedSeed : null, rows, problem: null }
}
