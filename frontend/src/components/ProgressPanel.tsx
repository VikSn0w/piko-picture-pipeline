import type { BatchProgress, Job } from '../types'
import { formatTime } from '../types'
import { checkpointShort } from '../services/checkpoints'
import { ModuleLoader } from './ModuleLoader'

const LABELS: Record<string, string> = {
  sampling: 'Generating image',
  loading: 'Loading model into the GPU',
  encoding: 'Encoding prompt',
  upscaling: 'Upscaling (hires pass)',
  decoding: 'Decoding image',
  saving: 'Saving image',
}

/** What is running right now, one slim row per thing, under the top bar on every page. */
export function ProgressPanel({ currentJob, batchProgress }: {
  currentJob?: Job
  batchProgress: BatchProgress
}) {
  if (!currentJob && !batchProgress) return null

  const progress = currentJob?.progress
  const phase = progress?.phase || 'processing'
  const detail = phase === 'sampling' && progress?.value != null
    ? `${progress.value} / ${progress.max} steps`
    : phase === 'loading' || phase === 'encoding'
      ? 'First use after the GPU was freed can take up to a minute'
      : currentJob ? checkpointShort(currentJob.settings.model) : undefined

  return (
    <section className="activity" aria-label="Activity" aria-live="polite">
      {currentJob && (
        <div className="activity-row">
          <div className="activity-label">
            <ModuleLoader size={20}/>
            <span>
              <strong>{LABELS[phase] ?? 'Processing job'}</strong>
              <small>{detail}</small>
            </span>
          </div>
          <progress max={100} value={progress?.percent ?? undefined} aria-label="Job progress"/>
          <span className="activity-pct">{progress?.percent != null ? `${progress.percent}%` : '…'}</span>
          <span className="activity-meta">
            {currentJob.elapsed_seconds != null && <span>Elapsed <b>{formatTime(currentJob.elapsed_seconds)}</b></span>}
            {progress?.eta_seconds != null && <span>ETA <b>~{formatTime(progress.eta_seconds)}</b></span>}
            {progress?.iterations_per_second != null && <span><b>{progress.iterations_per_second} it/s</b></span>}
          </span>
        </div>
      )}

      {batchProgress && batchProgress.finished < batchProgress.total && (
        <div className="activity-row batch">
          <div className="activity-label">
            <strong>Batch progress</strong>
            <small>
              {batchProgress.completed} completed
              {batchProgress.failed > 0 && ` · ${batchProgress.failed} failed or uncertain`}
            </small>
          </div>
          <progress max={batchProgress.total} value={batchProgress.finished} aria-label="Batch progress"/>
          <span className="activity-pct">{batchProgress.finished} / {batchProgress.total}</span>
          <span className="activity-meta">
            {batchProgress.remaining_seconds != null && batchProgress.finished < batchProgress.total &&
              <span>ETA <b>~{formatTime(batchProgress.remaining_seconds)}</b></span>}
          </span>
        </div>
      )}
    </section>
  )
}
