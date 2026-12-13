import { useEffect, useState } from 'react'
import type { Job } from '../types'
import { revisionTree } from '../services/revisions'

const LABEL: Record<string, string> = { generation: 'Original', img2img: 'Image-to-image', inpaint: 'Inpaint', upscale: 'Upscale' }

/** Thumbnails of every image in the revision tree of `job`; hidden when there is nothing to show. */
export function RevisionStrip({ job, image, onOpen }: {
  job: Job
  image: string
  onOpen: (image: string, job: Job) => void
}) {
  const [items, setItems] = useState<Job[]>([])

  useEffect(() => {
    const controller = new AbortController()
    revisionTree(job.id, controller.signal)
      .then(tree => setItems(tree.items))
      .catch(() => {
        // Older backend or transient error: the viewer works without the strip.
      })
    return () => controller.abort()
  }, [job.id])

  const thumbnails = items.flatMap(item => item.images.map(src => ({ item, src })))
  if (thumbnails.length < 2) return null

  return (
    <nav className="revision-strip" aria-label="Revisions">
      {thumbnails.map(({ item, src }) => (
        <button key={src} type="button" className={src === image ? 'selected' : ''}
          aria-current={src === image} title={LABEL[item.kind ?? ''] ?? item.kind} onClick={() => onOpen(src, item)}>
          <img src={src} alt={LABEL[item.kind ?? ''] ?? 'Revision'} loading="lazy"/>
          <small>{LABEL[item.kind ?? ''] ?? item.kind}</small>
        </button>
      ))}
    </nav>
  )
}
