import type { GalleryMeta, Job } from '../types'

export type GalleryEntry = { job: Job; image: string; meta?: GalleryMeta }
export type Block = { key: string; entries: GalleryEntry[]; seeds: string }

const SEED_LIST_MAX = 4

/** Where an image belongs: images of one multi-image job, or jobs queued together (same batch) with the same prompt.
 * Anything else stands alone. */
function groupKey(job: Job): string | null {
  if (job.batch_id) return `b:${job.batch_id}:${job.settings.prompt}`
  return job.images.length > 1 ? `j:${job.id}` : null
}

function describeSeeds(entries: GalleryEntry[]): string {
  const seeds = [...new Set(entries.map(e => e.job.settings.seed).filter((s): s is number => typeof s === 'number'))]
  if (!seeds.length) return 'random seeds'
  // One job with several images has a single seed: the images are not reproducible one by one.
  if (seeds.length === 1) return entries.length > 1 && new Set(entries.map(e => e.job.id)).size === 1
    ? `batch seed ${seeds[0]}` : `seed ${seeds[0]}`
  return `seeds ${seeds.slice(0, SEED_LIST_MAX).join(', ')}${seeds.length > SEED_LIST_MAX ? '…' : ''}`
}

/** Groups the images in the order given (a group takes the place of its first image) and lists the images
 * of a group oldest first, so seeds read in the order they were generated. */
export function groupBatches(items: GalleryEntry[]): Block[] {
  const blocks: Block[] = []
  const index = new Map<string, Block>()
  for (const entry of items) {
    const key = groupKey(entry.job)
    const existing = key ? index.get(key) : undefined
    if (existing) { existing.entries.push(entry); continue }
    const block: Block = { key: key ?? entry.image, entries: [entry], seeds: '' }
    if (key) index.set(key, block)
    blocks.push(block)
  }
  for (const block of blocks) {
    if (block.entries.length < 2) continue
    block.entries.sort((a, b) => a.job.created - b.job.created)
    block.seeds = describeSeeds(block.entries)
  }
  return blocks
}
