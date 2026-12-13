import { api } from './api'
import type { CheckpointId } from './checkpoints'

export type PromptProposal = {
  positive_prompt: string
  negative_prompt: string
  suggested_params: { steps: number; cfg: number; sampler: string; scheduler: string; width: number; height: number }
  variants: [string, string]
  notes: string
}

const SAMPLERS: readonly unknown[] = ['euler', 'euler_ancestral', 'dpmpp_2m', 'dpmpp_2m_sde', 'dpmpp_sde']
const isSize = (v: unknown): v is number =>
  typeof v === 'number' && Number.isInteger(v) && v >= 512 && v <= 2048 && v % 8 === 0

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function isText(value: unknown, min: number, max: number): value is string {
  return typeof value === 'string' && value.trim().length >= min && value.length <= max
}

function featureEnabled(data: unknown, key: string): boolean {
  if (!isRecord(data) || data.schema_version !== 1) return false
  const capability = data[key]
  return isRecord(capability) && capability.enabled === true && capability.api_version === 1
}

export async function promptGeneratorAvailable(signal: AbortSignal): Promise<boolean> {
  return featureEnabled(await api('assisted/capabilities', { signal }), 'prompt_generator')
}

export async function imageEvaluatorAvailable(signal: AbortSignal): Promise<boolean> {
  return featureEnabled(await api('assisted/capabilities', { signal }), 'image_evaluator')
}

export async function promptRefinerAvailable(signal: AbortSignal): Promise<boolean> {
  return featureEnabled(await api('assisted/capabilities', { signal }), 'prompt_refiner')
}

export type PromptRefinement = {
  evaluation_id: string
  positive_prompt: string
  negative_prompt: string
  removed: string[]
  added_positive: string[]
  added_negative: string[]
  notes: string
}

const isTags = (v: unknown): v is string[] => Array.isArray(v) && v.length <= 20 && v.every(t => isText(t, 1, 200))

/** Preview of prompt fixes for the problems an evaluation found. Never queues anything. */
export async function requestPromptRefinement(jobId: string, image: string, signal: AbortSignal): Promise<PromptRefinement> {
  const data: unknown = await api('assisted/prompt-refinements', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ job_id: jobId, image }), signal,
  })
  if (isRecord(data) && isText(data.evaluation_id, 1, 100) && isText(data.positive_prompt, 1, 4000)
    && isText(data.negative_prompt, 0, 4000) && isText(data.notes, 0, 600)
    && isTags(data.removed) && isTags(data.added_positive) && isTags(data.added_negative)) {
    return {
      evaluation_id: data.evaluation_id, positive_prompt: data.positive_prompt, negative_prompt: data.negative_prompt,
      removed: data.removed, added_positive: data.added_positive, added_negative: data.added_negative, notes: data.notes,
    }
  }
  throw new Error('Invalid prompt refinement')
}

export const EVALUATION_CATEGORIES = [
  ['prompt_adherence', 'Prompt adherence'], ['composition', 'Composition'], ['lighting', 'Lighting'],
  ['color', 'Color'], ['detail', 'Detail'], ['artifacts', 'Artifacts (10 = none)'], ['coherence', 'Coherence'],
] as const

type Category = typeof EVALUATION_CATEGORIES[number][0]

export type Evaluation = {
  id: string
  image: string
  created: number
  model: string
  scores: Record<Category, number>
  overall: number
  confidence: number
  summary: string
  issues: { category: Category; severity: 'low' | 'medium' | 'high'; description: string }[]
}

const isScore = (v: unknown): v is number => typeof v === 'number' && Number.isInteger(v) && v >= 1 && v <= 10
const categories: readonly string[] = EVALUATION_CATEGORIES.map(([key]) => key)

function toEvaluation(v: unknown): Evaluation {
  if (isRecord(v) && isText(v.id, 1, 100) && isText(v.image, 1, 300) && typeof v.created === 'number'
    && isText(v.model, 1, 100) && isRecord(v.scores) && isScore(v.overall) && isText(v.summary, 1, 600)
    && typeof v.confidence === 'number' && v.confidence >= 0 && v.confidence <= 1 && Array.isArray(v.issues)) {
    const raw = v.scores
    const scores = Object.fromEntries(categories.map(key => [key, raw[key]]))
    const issues = v.issues.filter((i: unknown): i is Evaluation['issues'][number] => isRecord(i)
      && categories.includes(String(i.category)) && ['low', 'medium', 'high'].includes(String(i.severity))
      && isText(i.description, 1, 300))
    if (categories.every(key => isScore(scores[key])) && issues.length === v.issues.length) {
      return {
        id: v.id, image: v.image, created: v.created, model: v.model, overall: v.overall,
        confidence: v.confidence, summary: v.summary, issues, scores: scores as Evaluation['scores'],
      }
    }
  }
  throw new Error('Invalid evaluation')
}

export async function listEvaluations(jobId: string, signal: AbortSignal): Promise<Evaluation[]> {
  const data: unknown = await api(`assisted/evaluations?job_id=${encodeURIComponent(jobId)}`, { signal })
  if (!Array.isArray(data)) throw new Error('Invalid evaluation list')
  return data.map(toEvaluation)
}

export async function requestEvaluation(jobId: string, image: string, signal: AbortSignal): Promise<Evaluation> {
  return toEvaluation(await api('assisted/evaluations', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ job_id: jobId, image }), signal,
  }))
}

export async function requestPromptProposal(
  description: string, model: CheckpointId, safe: boolean, signal: AbortSignal,
): Promise<PromptProposal> {
  const data: unknown = await api('assisted/prompts', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ description, model, safe }), signal,
  })
  if (isRecord(data) && isText(data.positive_prompt, 1, 4000) && isText(data.negative_prompt, 0, 4000)
    && isText(data.notes, 0, 1000) && Array.isArray(data.variants) && data.variants.length === 2) {
    const [first, second]: unknown[] = data.variants
    const params = data.suggested_params
    if (isText(first, 1, 4000) && isText(second, 1, 4000) && isRecord(params)) {
      const { steps, cfg, sampler, scheduler, width, height } = params
      if (typeof steps === 'number' && Number.isInteger(steps) && steps >= 1 && steps <= 100
        && typeof cfg === 'number' && Number.isFinite(cfg) && cfg >= 1 && cfg <= 20
        && typeof sampler === 'string' && SAMPLERS.includes(sampler)
        && (scheduler === 'normal' || scheduler === 'karras' || scheduler === 'simple') && isSize(width) && isSize(height)) {
        return {
          positive_prompt: data.positive_prompt, negative_prompt: data.negative_prompt,
          notes: data.notes, variants: [first, second],
          suggested_params: { steps, cfg, sampler, scheduler, width, height },
        }
      }
    }
  }
  throw new Error('Invalid prompt proposal')
}

export function promptProposalError(error: unknown, fallback = 'Could not get a proposal. You can still write your prompt manually.'): string {
  try {
    const body: unknown = error instanceof Error ? JSON.parse(error.message) : null
    if (isRecord(body) && isText(body.detail, 1, 200)) return body.detail
  } catch {
    // Transport failures and invalid responses may not have a JSON body.
  }
  return fallback
}
