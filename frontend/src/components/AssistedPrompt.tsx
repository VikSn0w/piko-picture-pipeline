import { useEffect, useRef, useState } from 'react'
import { Sparkles } from 'lucide-react'
import { promptGeneratorAvailable, promptProposalError, requestPromptProposal } from '../services/assisted'
import type { PromptProposal } from '../services/assisted'
import type { Settings } from '../types'
import type { CheckpointId } from '../services/checkpoints'
import { WorkerProgress } from './WorkerProgress'

type AppliedPrompt = Pick<Settings, 'prompt' | 'negative' | 'steps' | 'cfg' | 'sampler' | 'scheduler' | 'width' | 'height'>

const SAFE_KEY = 'pony-studio.assisted.safe'

/** Safe defaults are on unless the user turned them off on this device. */
function readSafe(): boolean {
  try {
    return localStorage.getItem(SAFE_KEY) !== 'off'
  } catch {
    return true
  }
}

export function AssistedPrompt({ model, disabled, onApply }: {
  model: CheckpointId
  disabled: boolean
  onApply: (prompt: AppliedPrompt) => void
}) {
  const [available, setAvailable] = useState(false)
  const [brief, setBrief] = useState('')
  const [safe, setSafe] = useState(readSafe)
  const [proposal, setProposal] = useState<PromptProposal | null>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [applied, setApplied] = useState(false)
  const inFlight = useRef<AbortController | null>(null)

  useEffect(() => {
    const discovery = new AbortController()
    void promptGeneratorAvailable(discovery.signal).then(result => {
      if (!discovery.signal.aborted) setAvailable(result)
    }).catch(() => {
      // Older or unreachable backends leave the manual flow unchanged.
    })
    return () => {
      discovery.abort()
      inFlight.current?.abort()
    }
  }, [])

  async function propose() {
    const description = brief.trim()
    if (!description || description.length > 2000 || inFlight.current || disabled) return
    const controller = new AbortController()
    inFlight.current = controller
    setPending(true)
    setError('')
    setApplied(false)
    setProposal(null)
    try {
      const result = await requestPromptProposal(description, model, safe, controller.signal)
      if (!controller.signal.aborted) setProposal(result)
    } catch (reason) {
      if (!controller.signal.aborted) setError(promptProposalError(reason))
    } finally {
      if (inFlight.current === controller) inFlight.current = null
      if (!controller.signal.aborted) setPending(false)
    }
  }

  function apply(prompt: string) {
    if (proposal) {
      onApply({ prompt, negative: proposal.negative_prompt, ...proposal.suggested_params })
      setApplied(true)
    }
  }

  if (!available) return null

  return (
    <details className="tool-row assisted-prompt">
      <summary><Sparkles size={16}/> Prompt assistant <span className="badge">Preview</span></summary>
      <div className="tool-body">
      <p className="field-hint">Get a suggestion from a brief in English or Italian. Nothing is queued until you click Generate.</p>
      <label htmlFor="assisted-brief">Image brief</label>
      <textarea id="assisted-brief" value={brief} maxLength={2000} disabled={pending}
        placeholder="A watercolor castle at sunset…"
        onChange={event => {
          setBrief(event.target.value)
          setProposal(null)
          setApplied(false)
          setError('')
        }}/>
      <label className="switch-row">
        <span>Safe defaults</span>
        <input type="checkbox" className="switch" checked={safe} disabled={pending}
          onChange={event => {
            setSafe(event.target.checked)
            setProposal(null)
            setApplied(false)
            try { localStorage.setItem(SAFE_KEY, event.target.checked ? 'on' : 'off') } catch { /* private mode: not remembered */ }
          }}/>
      </label>
      <small>{safe
        ? 'Adds rating_safe (Pony) or an nsfw negative (other checkpoints).'
        : 'Off: nothing is added or filtered, and adult tags from your brief are kept.'}</small>
      <button type="button" className="secondary" disabled={disabled || pending || !brief.trim()} onClick={propose}>
        {pending ? 'Preparing proposal…' : 'Get proposal'}
      </button>
      <WorkerProgress active={pending} fallback="Preparing your prompt proposal" />
      {error && <p className="error" role="alert">{error}</p>}
      {proposal && <div className="assisted-result" aria-label="Prompt proposal">
        <p><strong>Positive:</strong> {proposal.positive_prompt}</p>
        {proposal.negative_prompt && <p><strong>Negative:</strong> {proposal.negative_prompt}</p>}
        <p>
          {proposal.suggested_params.width}×{proposal.suggested_params.height} ·{' '}
          {proposal.suggested_params.steps} steps · CFG {proposal.suggested_params.cfg} ·{' '}
          {proposal.suggested_params.sampler} · {proposal.suggested_params.scheduler}
        </p>
        {proposal.notes && <p>{proposal.notes}</p>}
        <button type="button" className="secondary" disabled={disabled} onClick={() => apply(proposal.positive_prompt)}>
          Use suggested prompt
        </button>
        <ol>
          {proposal.variants.map((variant, index) => <li key={index}>
            <p>{variant}</p>
            <button type="button" className="secondary" disabled={disabled} onClick={() => apply(variant)}>
              Use variant {index + 1}
            </button>
          </li>)}
        </ol>
      </div>}
      {applied && <p role="status">Applied to the editor. Review before generating.</p>}
      </div>
    </details>
  )
}
