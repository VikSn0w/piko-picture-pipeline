import { CHECKPOINTS, checkpointShort } from './checkpoints'
import type { Job } from '../types'

export const NSFW_TAG = 'content:nsfw'
export type NsfwMode = 'hide' | 'blur' | 'show'
export type Visibility = 'visible' | 'hidden' | 'all'
export type GallerySort = 'newest' | 'oldest' | 'rating' | 'duration'
/** The view choices the user sets by hand; they are kept on this device until changed again. */
export type GalleryView = { visibility: Visibility; rating: string; sort: GallerySort }
export type GalleryFilters = {
  q: string; tags: string[]; exclude: string[]
  visibility: Visibility; rating: number | null; sort: GallerySort
}
export type Collection = { tag: string; images: number; jobs: number }

const NSFW_KEY = 'pony-studio.gallery.explicit'
const VIEW_KEY = 'pony-studio.gallery.view'
const DEFAULT_VIEW: GalleryView = { visibility: 'visible', rating: 'all', sort: 'newest' }

export function loadView(): GalleryView {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(VIEW_KEY) ?? 'null')
    if (typeof raw !== 'object' || raw === null) return DEFAULT_VIEW
    const v = raw as Record<string, unknown>
    return {
      visibility: v.visibility === 'hidden' || v.visibility === 'all' ? v.visibility : 'visible',
      rating: typeof v.rating === 'string' && /^[0-5]$/.test(v.rating) ? v.rating : 'all',
      sort: v.sort === 'oldest' || v.sort === 'rating' || v.sort === 'duration' ? v.sort : 'newest',
    }
  } catch {
    return DEFAULT_VIEW
  }
}

export function saveView(view: GalleryView) {
  try {
    localStorage.setItem(VIEW_KEY, JSON.stringify(view))
  } catch {
    // Storage disabled: the choice just lasts for this session.
  }
}

/** Explicit pictures are hidden unless the user chose otherwise on this device. */
export function loadNsfwMode(): NsfwMode {
  try {
    const value = localStorage.getItem(NSFW_KEY)
    return value === 'blur' || value === 'show' ? value : 'hide'
  } catch {
    return 'hide'
  }
}

export function saveNsfwMode(mode: NsfwMode) {
  try {
    localStorage.setItem(NSFW_KEY, mode)
  } catch {
    // Private mode / storage disabled: the choice just lasts for this session.
  }
}

/** The filters the server applies: the selected collections, and the explicit content unless asked for. */
export function buildFilters(q: string, tags: string[], mode: NsfwMode, view: GalleryView): GalleryFilters {
  return {
    q: q.trim(), tags, exclude: mode === 'hide' && !tags.includes(NSFW_TAG) ? [NSFW_TAG] : [],
    visibility: view.visibility, rating: view.rating === 'all' ? null : Number(view.rating), sort: view.sort,
  }
}

export const filtersKey = (filters: GalleryFilters) => JSON.stringify(filters)

export function historyQuery(filters: GalleryFilters, limit: number, offset: number) {
  const params = new URLSearchParams({
    limit: String(limit), offset: String(offset), visibility: filters.visibility, sort: filters.sort })
  if (filters.rating !== null) params.set('rating', String(filters.rating))
  if (filters.q) params.set('q', filters.q)
  if (filters.tags.length) params.set('tags', filters.tags.join(','))
  if (filters.exclude.length) params.set('exclude', filters.exclude.join(','))
  return params.toString()
}

/** Same rule as the server, for a job that arrives from the live feed (notes are not known yet). */
export function jobMatches(job: Job, filters: GalleryFilters) {
  // A fresh job is visible, unrated and the newest: it only belongs to views that can contain that.
  if (filters.visibility === 'hidden' || (filters.rating !== null && filters.rating !== 0) || filters.sort !== 'newest')
    return false
  const tags = job.tags ?? []
  if (!filters.tags.every(tag => tags.includes(tag))) return false
  if (filters.exclude.some(tag => tags.includes(tag))) return false
  const haystack = `${job.settings.prompt.toLowerCase()} ${tags.join(' ')}`
  return filters.q.toLowerCase().split(/\s+/).filter(Boolean).every(word => haystack.includes(word))
}

const LABELS: Record<string, string> = {
  'type:text': 'From text', 'type:base-image': 'From a base image', 'type:revision': 'Revisions', 'type:upscale': 'Upscales', 'type:edit': 'Edits', 'type:video': 'Videos',
  'format:portrait': 'Portrait', 'format:landscape': 'Landscape', 'format:square': 'Square',
  'feature:hires': 'Hires fix', 'feature:lora': 'With LoRA', 'feature:character': 'With character',
  'subject:person': 'People', 'subject:selfie': 'Selfies', 'subject:portrait': 'Portraits', 'subject:scenery': 'Scenery',
  'subject:city': 'City', 'subject:animal': 'Animals', 'subject:night': 'Night',
  'style:photo': 'Photo', 'style:illustration': 'Illustration', 'style:painting': 'Painting',
  'content:nsfw': 'Explicit',
}

export const TAG_GROUPS = [
  { prefix: 'model', title: 'Models' },
  { prefix: 'subject', title: 'Subjects' },
  { prefix: 'style', title: 'Style' },
  { prefix: 'format', title: 'Format' },
  { prefix: 'type', title: 'How it was made' },
  { prefix: 'feature', title: 'Features' },
  { prefix: 'content', title: 'Content' },
] as const

export function tagLabel(tag: string) {
  if (tag.startsWith('model:')) {
    const id = tag.slice('model:'.length)
    return checkpointShort(id)
  }
  return LABELS[tag] ?? tag.slice(tag.indexOf(':') + 1)
}

export type CollectionGroup = { title: string; items: (Collection & { label: string })[] }

/** The collections the server reports, grouped for the sidebar (models in the order of the model list). */
export function groupCollections(collections: Collection[]): CollectionGroup[] {
  const order = (tag: string) => {
    const i = CHECKPOINTS.findIndex(c => `model:${c.id}` === tag)
    return i < 0 ? CHECKPOINTS.length : i  // removed models after the current ones
  }
  return TAG_GROUPS.map(({ prefix, title }) => ({
    title,
    items: collections
      .filter(c => c.tag.startsWith(`${prefix}:`))
      .map(c => ({ ...c, label: tagLabel(c.tag) }))
      .sort((a, b) => prefix === 'model'
        ? (order(a.tag) === -1 ? 99 : order(a.tag)) - (order(b.tag) === -1 ? 99 : order(b.tag))
        : a.label.localeCompare(b.label)),
  })).filter(group => group.items.length)
}

/** Parses GET /api/gallery/collections; entries of the wrong shape are dropped. */
export function parseCollections(payload: unknown): Collection[] {
  const list: unknown = payload !== null && typeof payload === 'object' ? (payload as Record<string, unknown>).collections : null
  if (!Array.isArray(list)) return []
  return list.filter((c): c is Collection => c !== null && typeof c === 'object'
    && typeof (c as Collection).tag === 'string' && typeof (c as Collection).images === 'number'
    && typeof (c as Collection).jobs === 'number')
}
