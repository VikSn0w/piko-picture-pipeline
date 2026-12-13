import { useEffect, useId, useRef, useState } from 'react'
import { Brush, Eraser, Redo2, Trash2, Undo2 } from 'lucide-react'
import type { Job } from '../types'
import { AssistedMask } from './AssistedMask'
import { MaskCanvas } from './MaskCanvas'
import type { MaskCanvasHandle } from './MaskCanvas'
import { apiErrorMessage, requestRevision } from '../services/revisions'
import type { RevisionMode } from '../services/revisions'

const MAX_SOURCE_PIXELS = 2048 * 2048  // mirrors backend/services/corrector.py
const GROW = { min: 0, max: 64, initial: 8, removal: 24 }
const DENOISE = {
  img2img: { min: 0.2, max: 0.9, initial: 0.5 },
  inpaint: { min: 0.2, max: 1, initial: 0.75 },
} as const

/**
 * Manual Image Corrector: queue an img2img or inpaint revision of one image.
 * The original is never modified; the revision is a new job in the queue.
 */
export function RevisePanel({ job, image, onQueued, onCancel }: {
  job: Job
  image: string
  onQueued: (message: string) => void
  onCancel: () => void
}) {
  const [size, setSize] = useState<{ width: number; height: number } | null>(null)
  const modeName = useId()
  const [mode, setMode] = useState<RevisionMode>('inpaint')
  const [prompt, setPrompt] = useState(job.settings.prompt)
  const [negative, setNegative] = useState(job.settings.negative ?? '')
  const [denoise, setDenoise] = useState<Record<RevisionMode, number>>({
    img2img: DENOISE.img2img.initial, inpaint: DENOISE.inpaint.initial,
  })
  const [grow, setGrow] = useState<number>(GROW.initial)
  const [brush, setBrush] = useState(48)
  const [erase, setErase] = useState(false)
  const [feather, setFeather] = useState(8)
  const [detail, setDetail] = useState(false)
  const [history, setHistory] = useState({ canUndo: false, canRedo: false, empty: true })
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const mask = useRef<MaskCanvasHandle>(null)

  useEffect(() => {
    const probe = new Image()
    probe.onload = () => setSize({ width: probe.naturalWidth, height: probe.naturalHeight })
    probe.onerror = () => setError('Could not load the image.')
    probe.src = image
    return () => { probe.onload = probe.onerror = null }
  }, [image])

  useEffect(() => {
    // Window-level: focus often lands on <body> after a tool button becomes disabled.
    function onKey(e: KeyboardEvent) {
      if (mode !== 'inpaint' || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'z') return
      if (e.target instanceof HTMLElement && e.target.closest('textarea, input')) return
      e.preventDefault()
      if (e.shiftKey) mask.current?.redo()
      else mask.current?.undo()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [mode])

  const tooLarge = size !== null && size.width * size.height > MAX_SOURCE_PIXELS
  const needsMask = mode === 'inpaint' && history.empty

  function changeDetail(on: boolean) {
    setDetail(on)
    setDenoise(d => ({ ...d, inpaint: on ? 0.45 : DENOISE.inpaint.initial }))
  }

  async function submit() {
    setError('')
    const encoded = mode === 'inpaint' ? mask.current?.exportMask() : undefined
    if (mode === 'inpaint' && !encoded) {
      setError('Paint the area to repaint first.')
      return
    }
    setPending(true)
    try {
      await requestRevision(job.id, {
        image, mode, denoise: denoise[mode],
        ...(prompt.trim() && prompt !== job.settings.prompt ? { prompt: prompt.trim() } : {}),
        // Sent only when edited; the backend inherits the source negative otherwise. Empty is a valid choice.
        ...(negative !== (job.settings.negative ?? '') ? { negative: negative.trim() } : {}),
        ...(encoded ? { mask: encoded, mask_feather: feather, mask_grow: grow } : {}),
        ...(mode === 'inpaint' && detail ? { detail: true } : {}),
      })
      onQueued(mode === 'inpaint' && detail ? 'Detail pass added to queue' : mode === 'inpaint' ? 'Inpaint revision added to queue' : 'Image-to-image revision added to queue')
    } catch (reason) {
      setError(apiErrorMessage(reason, 'Could not queue the revision.'))
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="revise-panel">
      <div className="revise-canvas">
        {size && !tooLarge && <div className="revise-mask-surface" hidden={mode !== 'inpaint'}>
          <MaskCanvas ref={mask} src={image} width={size.width} height={size.height}
            brush={brush} erase={erase} onHistoryChange={setHistory}/>
        </div>}
        {(mode !== 'inpaint' || !size || tooLarge) && <img src={image} alt="Image to revise"/>}
      </div>

      <aside className="revise-controls" aria-label="Revision settings">
        <div className="revise-settings">
          <h3>Revise image</h3>
          <p className="revise-note">The original is kept. The revision is a new image in the queue.</p>

          {tooLarge
            ? <p className="error" role="alert">
                This image is too large to revise (max 2048×2048). Revise the original instead of an upscale.
              </p>
            : <>
              <fieldset className="revision-mode">
                <legend>Revision mode</legend>
                <div className="segmented">
                  {(['inpaint', 'img2img'] as const).map(m => (
                    <label key={m}>
                      <input type="radio" name={modeName} checked={mode === m} onChange={() => setMode(m)} />
                      <span>{m === 'inpaint' ? 'Repaint area' : 'Whole image'}</span>
                    </label>
                  ))}
                </div>
              </fieldset>

              {mode === 'inpaint' && <fieldset className="mask-tools">
                <legend>Mask</legend>
                <AssistedMask jobId={job.id} image={image} disabled={!size || pending} onApply={proposal => {
                  if (!mask.current) throw new Error('Mask editor is unavailable')
                  mask.current.applyMask(proposal)
                }} onQuickApplied={() => changeDetail(true)}/>
                <label className="detail-toggle">
                  <input type="checkbox" checked={detail} onChange={e => changeDetail(e.target.checked)}/>
                  <span>Redraw at full detail</span>
                </label>
                <small className="revise-hint">
                  Crops each area, repaints it enlarged and pastes it back: adds detail to small faces and hands.
                  Keeps the strength low (about 0.45) so the person stays the same.
                </small>
                <div className="mask-buttons">
                  <button type="button" aria-pressed={!erase} className={!erase ? 'selected' : ''}
                    onClick={() => setErase(false)} title="Brush"><Brush size={15}/></button>
                  <button type="button" aria-pressed={erase} className={erase ? 'selected' : ''}
                    onClick={() => setErase(true)} title="Eraser"><Eraser size={15}/></button>
                  <button type="button" disabled={!history.canUndo} onClick={() => mask.current?.undo()}
                    title="Undo (Ctrl+Z)" aria-label="Undo"><Undo2 size={15}/></button>
                  <button type="button" disabled={!history.canRedo} onClick={() => mask.current?.redo()}
                    title="Redo (Ctrl+Shift+Z)" aria-label="Redo"><Redo2 size={15}/></button>
                  <button type="button" disabled={!history.canUndo} onClick={() => mask.current?.clear()}
                    title="Clear mask" aria-label="Clear mask"><Trash2 size={15}/></button>
                </div>
                <label>Brush size <output>{brush}px</output>
                  <input type="range" min={4} max={256} value={brush} onChange={e => setBrush(Number(e.target.value))}/>
                </label>
                <label>Mask expansion <output>{grow}px</output>
                  <input type="range" min={GROW.min} max={GROW.max} value={grow} onChange={e => setGrow(Number(e.target.value))}/>
                </label>
                <small className="revise-hint">Repaints a margin around the mask so glows and soft edges are covered too.</small>
                <button type="button" className="secondary" onClick={() => {
                  setDenoise(d => ({ ...d, inpaint: 1 }))
                  setGrow(GROW.removal)
                }}>Remove object preset</button>
                <small className="revise-hint">Full redraw (strength 1.0) with a wider margin. Describe what should fill the gap, not the object.</small>
                <label>Edge softness <output>{feather}px</output>
                  <input type="range" min={0} max={31} value={feather} onChange={e => setFeather(Number(e.target.value))}/>
                </label>
              </fieldset>}

              <label>Prompt
                <textarea rows={4} value={prompt} maxLength={4000} onChange={e => setPrompt(e.target.value)}/>
              </label>

              <label>Negative prompt
                <textarea rows={2} value={negative} maxLength={4000} placeholder="Things to avoid"
                  onChange={e => setNegative(e.target.value)}/>
              </label>

              <label>Change strength <output>{denoise[mode].toFixed(2)}</output>
                <input type="range" step={0.05} min={DENOISE[mode].min} max={DENOISE[mode].max} value={denoise[mode]}
                  onChange={e => setDenoise(d => ({ ...d, [mode]: Number(e.target.value) }))}/>
              </label>
              <small className="revise-hint">
                {mode === 'inpaint'
                  ? 'Low keeps the painted area close to the original; 1.0 redraws it from scratch.'
                  : 'Low keeps composition and details; high changes the whole image.'}
              </small>
            </>}

        </div>
        <div className="revise-footer">
          {error && <p className="error" role="alert">{error}</p>}
          <div className="revise-actions">
            <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
            <button type="button" disabled={pending || tooLarge || !size || needsMask} onClick={submit}>
              {pending ? 'Queueing…' : 'Queue revision'}
            </button>
          </div>
        </div>
      </aside>
    </div>
  )
}
