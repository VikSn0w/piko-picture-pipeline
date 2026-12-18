import { Copy } from 'lucide-react'
import type { Job } from '../types'

/** What a video was made with: the movement that was asked for (to read and copy) and its settings. */
export function VideoInfo({ job, onNotice }: { job: Job; onNotice: (message: string) => void }) {
  const s = job.settings
  const details = [s.seconds ? `${s.seconds} s` : null, s.fps ? `${s.fps} fps` : null, s.quality, `${s.width}×${s.height}`, `seed ${s.seed ?? '—'}`]
    .filter(Boolean).join(' · ')
  return (
    <section className="video-info" aria-label="Video details">
      <h3>Movement</h3>
      <p>{s.prompt}</p>
      <div className="import-actions">
        <button type="button" className="ghost" onClick={() => {
          void navigator.clipboard?.writeText(s.prompt).then(() => onNotice('Movement copied'), () => onNotice('Could not copy'))
        }}><Copy size={14}/> Copy</button>
        {job.parent_job_id && <small className="meta">From image {job.parent_job_id.slice(0, 8)}</small>}
      </div>
      <small className="meta">{details}</small>
    </section>
  )
}
