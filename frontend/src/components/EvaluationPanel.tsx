import { useEffect, useRef, useState } from 'react'
import { Gauge, WandSparkles } from 'lucide-react'
import {
  EVALUATION_CATEGORIES, imageEvaluatorAvailable, listEvaluations, promptProposalError, promptRefinerAvailable,
  requestEvaluation, requestPromptRefinement,
} from '../services/assisted'
import type { Evaluation, PromptRefinement } from '../services/assisted'
import { WorkerProgress } from './WorkerProgress'

/** Automatic evaluation of one image. Deliberately separate from the user's star rating. */
export function EvaluationPanel({ jobId, image, baseline, onUsePrompt }: {
  jobId: string
  image: string
  /** The image this one was revised from, to show how the automatic scores moved. */
  baseline?: { jobId: string; image: string }
  onUsePrompt: (positive: string, negative: string) => void
}) {
  const [available, setAvailable] = useState(false)
  const [refinerAvailable, setRefinerAvailable] = useState(false)
  const [refinement, setRefinement] = useState<PromptRefinement | null>(null)
  const [refining, setRefining] = useState(false)
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null)
  const [before, setBefore] = useState<Evaluation | null>(null)
  const baselineJob = baseline?.jobId
  const baselineImage = baseline?.image
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const inFlight = useRef<AbortController | null>(null)

  useEffect(() => {
    // The viewer remounts this panel per image (key), so state starts clean.
    const controller = new AbortController()
    void (async () => {
      try {
        if (!await imageEvaluatorAvailable(controller.signal)) return
        setAvailable(true)
        void promptRefinerAvailable(controller.signal).then(ok => { if (!controller.signal.aborted) setRefinerAvailable(ok) }).catch(() => {})
        const latest = (await listEvaluations(jobId, controller.signal)).find(e => e.image === image)
        if (!controller.signal.aborted) setEvaluation(latest ?? null)
        if (baselineJob && baselineImage) {
          const earlier = (await listEvaluations(baselineJob, controller.signal)).find(e => e.image === baselineImage)
          if (!controller.signal.aborted) setBefore(earlier ?? null)
        }
      } catch {
        // Older or unreachable backends: no panel, the viewer works as before.
      }
    })()
    return () => {
      controller.abort()
      inFlight.current?.abort()
      inFlight.current = null
      setPending(false)
      setRefining(false)
    }
  }, [jobId, image, baselineJob, baselineImage])

  async function evaluate() {
    if (inFlight.current) return
    const controller = new AbortController()
    inFlight.current = controller
    setPending(true)
    setError('')
    try {
      const result = await requestEvaluation(jobId, image, controller.signal)
      if (!controller.signal.aborted) { setEvaluation(result); setRefinement(null) }
    } catch (reason) {
      if (!controller.signal.aborted) setError(promptProposalError(reason, 'Could not evaluate this image.'))
    } finally {
      if (inFlight.current === controller) {
        inFlight.current = null
        setPending(false)
      }
    }
  }

  async function refine() {
    if (inFlight.current) return
    const controller = new AbortController()
    inFlight.current = controller
    setRefining(true)
    setError('')
    try {
      const result = await requestPromptRefinement(jobId, image, controller.signal)
      if (!controller.signal.aborted) setRefinement(result)
    } catch (reason) {
      if (!controller.signal.aborted) setError(promptProposalError(reason, 'Could not suggest prompt fixes.'))
    } finally {
      if (inFlight.current === controller) {
        inFlight.current = null
        setRefining(false)
      }
    }
  }

  if (!available) return null

  return (
    <section className="evaluation-panel" aria-labelledby="evaluation-title">
      <header>
        <h3 id="evaluation-title"><Gauge size={16}/> Automatic evaluation <small>Preview</small></h3>
        <button type="button" className="secondary" disabled={pending} onClick={evaluate}>
          {pending ? 'Evaluating…' : evaluation ? 'Evaluate again' : 'Evaluate image'}
        </button>
      </header>
      <p className="evaluation-note">AI estimate, kept separate from your star rating.</p>
      <WorkerProgress active={pending} fallback="Analysing the image on the GPU" />
      {error && <p className="error" role="alert">{error}</p>}
      {evaluation && <div className="evaluation-result">
        <p className="evaluation-overall">
          <strong>{evaluation.overall}/10</strong> overall · confidence {Math.round(evaluation.confidence * 100)}%
        </p>
        {before && <p className="evaluation-compare" aria-label="Change since the original">
          Original <strong>{before.overall}/10</strong> → now <strong>{evaluation.overall}/10</strong>{' '}
          <b className={evaluation.overall > before.overall ? 'up' : evaluation.overall < before.overall ? 'down' : ''}>
            ({evaluation.overall >= before.overall ? '+' : '−'}{Math.abs(evaluation.overall - before.overall)})
          </b>
          {EVALUATION_CATEGORIES.filter(([key]) => evaluation.scores[key] !== before.scores[key]).map(([key, label]) =>
            <small key={key}> · {label} {before.scores[key]}→{evaluation.scores[key]}</small>)}
          <small> · automatic scores, indicative only</small>
        </p>}
        <ul className="evaluation-scores">
          {EVALUATION_CATEGORIES.map(([key, label]) => <li key={key}>
            <span>{label}</span>
            <meter min={1} max={10} low={4} high={7} optimum={10} value={evaluation.scores[key]}/>
            <b>{evaluation.scores[key]}</b>
          </li>)}
        </ul>
        <p>{evaluation.summary}</p>
        {evaluation.issues.length > 0 && <ul className="evaluation-issues">
          {evaluation.issues.map((issue, index) => <li key={index} className={`severity-${issue.severity}`}>
            <span>{issue.severity}</span> {issue.description}
          </li>)}
        </ul>}
        {refinerAvailable && evaluation.issues.length > 0 && <button type="button" className="secondary"
          disabled={pending || refining} onClick={refine}>
          <WandSparkles size={14}/> {refining ? 'Thinking…' : refinement ? 'Suggest again' : 'Suggest prompt fixes'}
        </button>}
        <WorkerProgress active={refining} fallback="Reading the problems and editing the prompt" />
        {refinement && <div className="prompt-fix" role="region" aria-label="Suggested prompt fixes">
          <p className="evaluation-note">Preview only: nothing is queued. Review the changes, then use them in Create.</p>
          {refinement.removed.length > 0 && <p>Removed: {refinement.removed.map(t => <del key={t}>{t}</del>)}</p>}
          {refinement.added_positive.length > 0 && <p>Added: {refinement.added_positive.map(t => <ins key={t}>{t}</ins>)}</p>}
          {refinement.added_negative.length > 0 && <p>Negative: {refinement.added_negative.map(t => <ins key={t}>{t}</ins>)}</p>}
          {refinement.notes && <small>{refinement.notes}</small>}
          <div className="actions">
            <button type="button" onClick={() => onUsePrompt(refinement.positive_prompt, refinement.negative_prompt)}>
              Use in Create
            </button>
            <button type="button" className="secondary" onClick={() => setRefinement(null)}>Dismiss</button>
          </div>
        </div>}
        <small>{evaluation.model} · {new Date(evaluation.created * 1000).toLocaleString()}</small>
      </div>}
    </section>
  )
}
