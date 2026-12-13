import { Star } from 'lucide-react'
import type { Job } from '../types'

export function ImageControls({ job, image, imageBusy, onUpdate, compact = false }: {
  job: Job
  image: string
  imageBusy: boolean
  onUpdate: (job: Job, image: string, patch: Record<string, string | number | boolean>) => void
  /** Stars only (gallery cards); the viewer shows the full set. */
  compact?: boolean
}) {
  const meta = job.gallery_meta?.[image]
  const rating = meta?.rating || 0

  return (
    <div className={'gallery-controls' + (compact ? ' compact' : '')}>
      <div className="star-rating" role="group" aria-label="Rating">
        {[1, 2, 3, 4, 5].map(star => (
          <button
            key={star}
            className={'rating-star' + (star <= rating ? ' rated' : '')}
            aria-label={`Rate ${star} stars`}
            aria-pressed={star === rating}
            title={`${star} stars`}
            disabled={imageBusy}
            onClick={() => onUpdate(job, image, { rating: rating === star ? 0 : star })}>
            <Star size={compact ? 15 : 18} fill={star <= rating ? 'currentColor' : 'none'}/>
          </button>
        ))}
      </div>

      {!compact && <div className="image-management">
        <button
          disabled={imageBusy}
          title={meta?.note || 'Add feedback note'}
          onClick={() => {
            const note = window.prompt('Image feedback', meta?.note || '')
            if (note !== null) onUpdate(job, image, { note })
          }}>
          Note
        </button>

        <button
          disabled={imageBusy}
          onClick={() => onUpdate(job, image, { hidden: !meta?.hidden })}>
          {meta?.hidden ? 'Restore' : 'Hide'}
        </button>

        <button
          className="delete-image"
          disabled={imageBusy}
          title="Moves the image to the Trash; restorable for 7 days"
          onClick={() => onUpdate(job, image, { delete: true })}>
          Delete
        </button>
      </div>}
    </div>
  )
}
