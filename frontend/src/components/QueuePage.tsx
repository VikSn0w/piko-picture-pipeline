import type { Job } from '../types'
import { formatTime } from '../types'
import { checkpointShort } from '../services/checkpoints'

const PENDING = ['waiting', 'dispatching', 'queued', 'running']

const STATE_LABEL: Record<string, string> = {
  waiting: 'Waiting', dispatching: 'Starting', queued: 'Queued', running: 'Running',
  completed: 'Done', failed: 'Failed', uncertain: 'Uncertain',
}

function kindLabel(job: Job) {
  if (job.kind === 'upscale') return `Upscale ${job.scale}×`
  if (job.settings.edit) return 'Edit'
  if (job.kind === 'inpaint') return job.settings.detail_boxes ? 'Detail' : 'Inpaint'
  if (job.kind === 'img2img') return 'Img2img'
  return null
}

function JobRow({ job }: { job: Job }) {
  const kind = kindLabel(job)
  const percent = job.progress?.percent
  return (
    <article className="job">
      <div className="job-thumb">
        {job.images[0] ? <img src={job.images[0]} alt="" loading="lazy"/> : <span className={'dot ' + job.state}/>}
      </div>
      <div className="job-main">
        <div className="job-line">
          <span className={'job-state ' + job.state}><i/>{STATE_LABEL[job.state] ?? job.state}</span>
          <small className="num">
            {[kind, job.kind === 'upscale' ? null : checkpointShort(job.settings.model), `${job.settings.width}×${job.settings.height}`,
              job.kind === 'upscale' ? null : `${job.settings.steps} steps`, job.kind === 'upscale' ? null : `seed ${job.settings.seed}`,
              job.duration_seconds != null ? formatTime(job.duration_seconds) : null]
              .filter(Boolean).join(' · ')}
          </small>
        </div>
        <p className="job-prompt">{job.settings.prompt}</p>
        {job.state === 'running' && <progress max={100} value={percent ?? undefined} aria-label="Job progress"/>}
        {job.error && <p className="error">{job.error}</p>}
      </div>
    </article>
  )
}

export function QueuePage({ jobs }: { jobs: Job[] }) {
  const active = jobs.filter(j => PENDING.includes(j.state)).sort((a, b) => a.created - b.created)
  const finished = jobs.filter(j => !PENDING.includes(j.state)).sort((a, b) => b.created - a.created)

  return (
    <div className="queue">
      {active.length > 0 && (
        <section aria-label="In progress">
          <h2>In progress <span className="count">{active.length}</span></h2>
          <div className="job-list">{active.map(job => <JobRow key={job.id} job={job}/>)}</div>
        </section>
      )}
      {finished.length > 0 && (
        <section aria-label="Recent">
          <h2>Recent</h2>
          <div className="job-list">{finished.map(job => <JobRow key={job.id} job={job}/>)}</div>
        </section>
      )}
      {!jobs.length && <p className="empty-state">No jobs yet. Anything you generate shows up here while it runs.</p>}
    </div>
  )
}
