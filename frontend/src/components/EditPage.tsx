import { useEffect, useRef, useState } from 'react'
import { Download, ImagePlus, Pencil } from 'lucide-react'
import type { Job, LoraSetting } from '../types'
import { formatTime } from '../types'
import { listReferences, referenceImageUrl, uploadReference, type Reference, type StoredReference } from '../services/references'
import { apiErrorMessage } from '../services/revisions'
import { EDIT_EXAMPLES, requestEdit } from '../services/edit'
import { LoraPicker } from './LoraPicker'
import { CharacterPanel } from './CharacterPanel'
import { DismissibleNote } from './DismissibleNote'
import { AutoFixSwitch } from './AutoFixSwitch'
import { useAutoFix } from '../services/autofix'

const PENDING = ['waiting', 'dispatching', 'queued', 'running']
const FORMATS = ['image/png', 'image/jpeg', 'image/webp']

/** Change a photo with an instruction ("put her in a red jacket"): FLUX.2 klein in edit mode. */
export function EditPage({ jobs, photo, onPhoto, onOpenViewer, onNotice }: {
  jobs: Job[]
  photo: Reference | null
  onPhoto: (photo: Reference | null) => void
  onOpenViewer: (image: string, job?: Job) => void
  onNotice: (message: string) => void
}) {
  const autofix = useAutoFix()
  const [prompt, setPrompt] = useState('')
  const [variations, setVariations] = useState(1)
  const [loras, setLoras] = useState<LoraSetting[]>([])
  const [face, setFace] = useState<string | null>(null)
  const [recent, setRecent] = useState<StoredReference[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  const photoId = photo?.id ?? null
  useEffect(() => {
    const controller = new AbortController()
    void listReferences(controller.signal)
      .then(items => { if (!controller.signal.aborted) setRecent(items) })
      .catch(() => { /* the strip stays empty */ })
    return () => controller.abort()
  }, [photoId])

  async function pick(file: File | undefined) {
    if (!file) return
    setError('')
    if (!FORMATS.includes(file.type)) { setError('Only PNG, JPEG and WebP photos'); return }
    setBusy(true)
    try {
      onPhoto(await uploadReference(file))
    } catch (reason) {
      setError(apiErrorMessage(reason, 'Could not use this photo.'))
    } finally {
      setBusy(false)
    }
  }

  async function start() {
    if (!photo || !prompt.trim()) return
    setBusy(true)
    setError('')
    try {
      const ids = await requestEdit(photo.id, prompt.trim(), variations, loras, face, autofix.active)
      onNotice(`${ids.length} edit${ids.length === 1 ? '' : 's'} added to the queue`)
    } catch (reason) {
      setError(apiErrorMessage(reason, 'Could not queue the edit.'))
    } finally {
      setBusy(false)
    }
  }

  const mine = jobs.filter(job => job.settings.edit).sort((a, b) => b.created - a.created).slice(0, 12)

  return (
    <div className="edit-page">
      <section className="edit-form">
        <h2>Edit a photo</h2>
        <p className="edit-hint">
          Describe what to change; the rest of the photo is kept. Works best with one clear change at a time.
        </p>
        <DismissibleNote id="edit-photos">Reminder: edit photos of yourself or of adults who agreed.</DismissibleNote>

        {photo
          ? <div className="edit-photo">
              <img src={referenceImageUrl(photo.id)} alt="The photo to edit"/>
              <div>
                <b className="num">{photo.width} × {photo.height}</b>
                <button type="button" className="secondary" disabled={busy} onClick={() => onPhoto(null)}>Choose another</button>
              </div>
            </div>
          : <div className={'dropzone' + (dragging ? ' over' : '')} role="button" tabIndex={0}
              onClick={() => input.current?.click()}
              onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.current?.click() } }}
              onDragOver={e => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)}
              onDrop={e => { e.preventDefault(); setDragging(false); void pick(e.dataTransfer.files[0]) }}>
              <ImagePlus size={22} aria-hidden="true"/>
              <strong>Drop a photo here or click to choose</strong>
              <small>PNG, JPEG or WebP · up to 10 MB</small>
            </div>}
        <input ref={input} type="file" hidden accept="image/png,image/jpeg,image/webp" aria-label="Choose a photo to edit"
          onChange={e => { void pick(e.target.files?.[0]); e.target.value = '' }}/>

        {!photo && recent.length > 0 && <div className="field">
          <label>Recent photos</label>
          <ul className="character-list">
            {recent.slice(0, 8).map(item => (
              <li key={item.id}>
                <button type="button" disabled={busy} onClick={() => onPhoto(item)} aria-label={`Use photo ${item.width} by ${item.height}`}>
                  <img src={referenceImageUrl(item.id)} alt="" loading="lazy"/>
                </button>
              </li>
            ))}
          </ul>
        </div>}

        <label className="field">What should change?
          <textarea rows={3} value={prompt} maxLength={2000} placeholder="e.g. Change the jacket to a red leather jacket"
            onChange={e => setPrompt(e.target.value)}/>
        </label>
        <div className="edit-examples" role="group" aria-label="Examples">
          {EDIT_EXAMPLES.map(text => <button key={text} type="button" className="secondary" onClick={() => setPrompt(text)}>{text}</button>)}
        </div>

        <details className="tool-row" open={face ? true : undefined}>
          <summary>Keep a face{face && <span className="badge">On</span>}</summary>
          <div className="tool-body">
            <CharacterPanel value={face} onChange={setFace} disabled={busy} title="Face photo" note="(optional)"
              hint="Pick or add a close-up of the face to keep. The edit then looks much more like that person. In the instruction, also describe the face (age, eyebrows, moustache) and say to keep it the same."/>
          </div>
        </details>

        <details className="tool-row">
          <summary>Style (LoRA)</summary>
          <div className="tool-body">
            <LoraPicker value={loras} onChange={setLoras} disabled={busy}/>
            <small className="field-hint">LoRAs for Klein (<code>klein9b_…</code>) change the style and the look of the result.</small>
          </div>
        </details>

        <div className="upscale-actions">
          <div className="segmented" role="radiogroup" aria-label="Variations">
            {[1, 2, 3, 4].map(n => (
              <label key={n}>
                <input type="radio" name="edit-variations" checked={variations === n} onChange={() => setVariations(n)}/>
                <span>{n}</span>
              </label>
            ))}
          </div>
          <button className="primary" disabled={busy || !photo || !prompt.trim()} onClick={() => void start()}>
            <Pencil size={16} aria-hidden="true"/>{busy ? 'Working…' : variations > 1 ? `Edit · ${variations} variations` : 'Edit'}
          </button>
        </div>
        <AutoFixSwitch/>
        {error && <p className="error" role="alert">{error}</p>}
      </section>

      <section className="edit-results">
        <h2>Recent edits</h2>
        {!mine.length && <p className="empty-state">Nothing yet. Finished edits stay in the Gallery, under Edits.</p>}
        <div className="job-list">
          {mine.map(job => {
            const image = job.images[0]
            return (
              <article key={job.id} className="job edit-job">
                {job.settings.character && <img className="edit-before" src={referenceImageUrl(job.settings.character)} alt="Original photo" loading="lazy"/>}
                <button className="job-thumb" disabled={!image} aria-label="Open the edited image"
                  onClick={() => image && onOpenViewer(image, job)}>
                  {image ? <img src={image} alt="" loading="lazy"/> : <span className={'dot ' + job.state}/>}
                </button>
                <div className="job-main">
                  <div className="job-line">
                    <span className={'job-state ' + job.state}><i/>{PENDING.includes(job.state) ? 'In progress' : job.state === 'completed' ? 'Done' : 'Failed'}</span>
                    <small className="num">{job.duration_seconds != null ? formatTime(job.duration_seconds) : ''}</small>
                  </div>
                  <p className="job-prompt">{job.settings.prompt}</p>
                  {job.state === 'running' && <progress max={100} value={job.progress?.percent ?? undefined} aria-label="Edit progress"/>}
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
