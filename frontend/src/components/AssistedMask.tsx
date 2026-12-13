import { useEffect, useRef, useState } from 'react'
import { api } from '../services/api'
import { apiErrorMessage } from '../services/revisions'
import { WorkerProgress } from './WorkerProgress'

const QUICK = [['Face', 'face'], ['Hands', 'hands'], ['Eyes', 'eyes']] as const

function loadMask(encoded: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error('Could not read the mask'))
    img.src = `data:image/png;base64,${encoded}`
  })
}

export function AssistedMask({ jobId, image, disabled, onApply, onQuickApplied }: {
  jobId: string
  image: string
  disabled: boolean
  onApply: (mask: HTMLImageElement) => void
  /** Called after a one-click preset (Face, Hands…) has put its mask on the canvas. */
  onQuickApplied?: () => void
}) {
  const [available, setAvailable] = useState(false)
  const [concept, setConcept] = useState('')
  const [pending, setPending] = useState(false)
  const [proposal, setProposal] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const inFlight = useRef<AbortController | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    void api('assisted/capabilities', { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setAvailable(data?.schema_version === 1 &&
        data?.image_masker?.enabled === true && data?.image_masker?.api_version === 1)
    }).catch(() => { /* Keep the manual tools available. */ })
    return () => { controller.abort(); inFlight.current?.abort() }
  }, [])

  async function suggest(requested = concept, quick = false) {
    const wanted = requested.trim()
    if (!wanted || inFlight.current || disabled) return
    const controller = new AbortController()
    inFlight.current = controller
    setPending(true)
    setError('')
    setStatus('')
    setProposal(null)
    try {
      const data: unknown = await api('assisted/masks', {
        method: 'POST', signal: controller.signal, headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job_id: jobId, image, concept: wanted }),
      })
      if (controller.signal.aborted) return
      if (!data || typeof data !== 'object' || !('mask_png' in data)) throw new Error('Invalid mask response')
      if (data.mask_png === null) setStatus('No matching object. Try a short English phrase or paint manually.')
      else if (typeof data.mask_png === 'string' && data.mask_png.length > 0) {
        if (quick) {
          onApply(await loadMask(data.mask_png))
          setStatus(`${wanted[0].toUpperCase()}${wanted.slice(1)} selected. Check it, then queue the revision.`)
          onQuickApplied?.()
        } else setProposal(data.mask_png)
      } else throw new Error('Invalid mask response')
    } catch (reason) {
      if (!controller.signal.aborted) setError(apiErrorMessage(reason, 'Could not suggest a mask. You can still paint manually.'))
    } finally {
      inFlight.current = null
      if (!controller.signal.aborted) setPending(false)
    }
  }

  if (!available) return null
  return (
    <div className="assisted-prompt">
      <div className="quick-masks" role="group" aria-label="Select automatically">
        {QUICK.map(([label, word]) => (
          <button key={word} type="button" className="secondary" disabled={disabled || pending}
            onClick={() => { setConcept(word); void suggest(word, true) }}>{label}</button>
        ))}
      </div>
      <label>Object to mask (English)
        <input value={concept} maxLength={120} placeholder="e.g. transparent umbrella" disabled={pending || disabled}
          onChange={event => { setConcept(event.target.value); setProposal(null); setStatus(''); setError('') }}/>
      </label>
      <button type="button" className="secondary" disabled={disabled || pending || !concept.trim()} onClick={() => void suggest()}>
        {pending ? 'Finding object…' : 'Suggest mask'}
      </button>
      <WorkerProgress active={pending} fallback="Finding object" />
      {status && <small role="status">{status}</small>}
      {error && <small role="alert">{error}</small>}
      {proposal && <div>
        <img key={proposal} src={`data:image/png;base64,${proposal}`} alt="Suggested mask" width={120}
          style={{ maxHeight: 120, objectFit: 'contain' }} />
        <button type="button" disabled={disabled} onClick={event => {
          const preview = event.currentTarget.parentElement?.querySelector('img')
          if (!preview?.complete || !preview.naturalWidth) return
          try {
            onApply(preview)
            setProposal(null)
            setStatus('Mask applied. Refine it before queueing the revision.')
          } catch {
            setError('Could not apply the proposed mask.')
          }
        }}>Apply mask</button>
      </div>}
    </div>
  )
}
