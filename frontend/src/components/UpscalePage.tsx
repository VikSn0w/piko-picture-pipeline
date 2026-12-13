import { useRef, useState } from 'react'
import { Download, ImagePlus, Maximize, X } from 'lucide-react'
import type { Job } from '../types'
import { formatTime } from '../types'
import { apiErrorMessage } from '../services/revisions'
import {
  previewOf, readSize, refineProblem, REFINE_STRENGTH, upscaleFile, upscaleProblem, UPSCALE_MAX_FILES, UPSCALE_MAX_PIXELS,
  type UpscaleScale,
} from '../services/upscale'

type Picked = { key: string; file: File; url: string | null; size: { width: number; height: number } | null; problem: string | null }

const PENDING = ['waiting', 'dispatching', 'queued', 'running']
const isUpload = (job: Job) => job.kind === 'upscale' && !!job.source_image?.startsWith('up:')

export function UpscalePage({ jobs, onOpenViewer, onNotice }: {
  jobs: Job[]
  onOpenViewer: (image: string, job?: Job) => void
  onNotice: (message: string) => void
}) {
  const [picked, setPicked] = useState<Picked[]>([])
  const [scale, setScale] = useState<UpscaleScale>(2)
  const [detail, setDetail] = useState(false)
  const [strength, setStrength] = useState<number>(REFINE_STRENGTH.initial)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  async function add(files: File[]) {
    setError('')
    const room = UPSCALE_MAX_FILES - picked.length
    if (files.length > room) setError(`Up to ${UPSCALE_MAX_FILES} images at a time: ${Math.max(0, room)} more fit.`)
    const next: Picked[] = []
    for (const file of files.slice(0, Math.max(0, room))) {
      const size = await readSize(file)
      next.push({ key: crypto.randomUUID(), file, url: await previewOf(file), size, problem: upscaleProblem(file, size) })
    }
    setPicked(current => [...current, ...next])
  }

  function remove(key: string) {
    setPicked(current => current.filter(p => p.key !== key))
  }

  /** A file's own problem, or (with Add detail on) the size limit of the detailed result at the chosen scale. */
  const problemOf = (p: Picked) => p.problem ?? (detail ? refineProblem(p.size, scale) : null)
  const ready = picked.filter(p => !problemOf(p))

  async function start() {
    setBusy(true)
    setError('')
    const failed: Picked[] = []
    let sent = 0
    let lastError = ''
    for (const item of ready) {
      try {
        await upscaleFile(item.file, scale, detail ? strength : undefined)
        sent += 1
      } catch (e) {
        failed.push(item)
        lastError = apiErrorMessage(e, 'Could not queue this image.')
      }
    }
    setPicked(current => current.filter(p => problemOf(p) || failed.some(f => f.key === p.key)))
    if (sent) onNotice(`${sent} image${sent === 1 ? '' : 's'} sent to the upscaler`)
    if (failed.length) setError(`${failed.length} not sent: ${lastError}`)
    setBusy(false)
  }

  const mine = jobs.filter(isUpload).sort((a, b) => b.created - a.created).slice(0, 12)

  return (
    <div className="upscale">
      <section className="upscale-form">
        <h2>Upscale your images</h2>
        <p className="upscale-hint">
          Enlarges an image as it is, without generating anything (RealESRGAN). The picture is kept only while it is
          processed; the result goes to your Gallery under Upscales.
        </p>

        <div className={'dropzone' + (dragging ? ' over' : '')} role="button" tabIndex={0}
          onClick={() => input.current?.click()}
          onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.current?.click() } }}
          onDragOver={e => { e.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={e => { e.preventDefault(); setDragging(false); void add([...e.dataTransfer.files]) }}>
          <ImagePlus size={22} aria-hidden="true"/>
          <strong>Drop images here or click to choose</strong>
          <small>PNG, JPEG or WebP · up to {(UPSCALE_MAX_PIXELS / 1e6).toFixed(1)} MP each (about 1448 × 1448) · {UPSCALE_MAX_FILES} at a time</small>
          <input ref={input} type="file" multiple hidden accept="image/png,image/jpeg,image/webp"
            aria-label="Choose images to upscale"
            onChange={e => { void add([...(e.target.files ?? [])]); e.target.value = '' }}/>
        </div>

        {picked.length > 0 && (
          <ul className="upscale-picked">
            {picked.map(p => (
              <li key={p.key} className={problemOf(p) ? 'bad' : ''}>
                {p.url ? <img src={p.url} alt=""/> : <span className="thumb-missing"><ImagePlus size={16} aria-hidden="true"/></span>}
                <div>
                  <span className="name">{p.file.name}</span>
                  <small>
                    {problemOf(p) ?? (p.size ? `${p.size.width} × ${p.size.height}  →  ${p.size.width * scale} × ${p.size.height * scale}` : '')}
                  </small>
                </div>
                <button className="icon ghost" aria-label={`Remove ${p.file.name}`} onClick={() => remove(p.key)}><X size={15}/></button>
              </li>
            ))}
          </ul>
        )}

        <div className="upscale-detail">
          <label className="detail-toggle">
            <input type="checkbox" checked={detail} onChange={e => setDetail(e.target.checked)}/>
            <span>Add detail</span>
          </label>
          <small className="upscale-hint">
            After enlarging, repaints the result tile by tile with an SDXL model (Lustify v9) for more natural skin,
            hair and fabric. Slower: about a minute for a 6 MP result. Keeps the composition.
          </small>
          {detail && <label className="upscale-strength">Strength <output>{strength.toFixed(2)}</output>
            <input type="range" min={REFINE_STRENGTH.min} max={REFINE_STRENGTH.max} step={0.05} value={strength}
              onChange={e => setStrength(Number(e.target.value))}/>
          </label>}
        </div>

        <div className="upscale-actions">
          <div className="segmented" role="radiogroup" aria-label="Enlargement">
            {([2, 4] as const).map(s => (
              <label key={s}>
                <input type="radio" name="upscale-scale" checked={scale === s} onChange={() => setScale(s)}/>
                <span>{s}×</span>
              </label>
            ))}
          </div>
          <button className="primary" disabled={busy || !ready.length} onClick={() => void start()}>
            <Maximize size={16} aria-hidden="true"/>
            {busy ? 'Sending…' : ready.length > 1 ? `Upscale ${ready.length} images` : 'Upscale'}
          </button>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
      </section>

      <section className="upscale-results">
        <h2>Recent upscales</h2>
        {!mine.length && <p className="empty-state">Nothing yet. Finished upscales stay in the Gallery.</p>}
        <div className="job-list">
          {mine.map(job => {
            const image = job.images[0]
            return (
              <article key={job.id} className="job">
                <button className="job-thumb" disabled={!image} aria-label="Open the upscaled image"
                  onClick={() => image && onOpenViewer(image, job)}>
                  {image ? <img src={image} alt="" loading="lazy"/> : <span className={'dot ' + job.state}/>}
                </button>
                <div className="job-main">
                  <div className="job-line">
                    <span className={'job-state ' + job.state}><i/>{PENDING.includes(job.state) ? 'In progress' : job.state === 'completed' ? 'Done' : 'Failed'}</span>
                    <small className="num">
                      {[`${job.scale}×`, `${job.settings.width} × ${job.settings.height}`,
                        job.duration_seconds != null ? formatTime(job.duration_seconds) : null].filter(Boolean).join(' · ')}
                    </small>
                  </div>
                  <p className="job-prompt">{job.settings.prompt}</p>
                  {job.state === 'running' && <progress max={100} value={job.progress?.percent ?? undefined} aria-label="Upscale progress"/>}
                  {job.error && <p className="error">{job.error}</p>}
                  {image && <a className="secondary upscale-download" href={image} download><Download size={14} aria-hidden="true"/> Download</a>}
                </div>
              </article>
            )
          })}
        </div>
      </section>
    </div>
  )
}
