import { useWorkerStatus } from '../hooks/useWorkerStatus'
import { describeWorkerStatus } from '../services/workerStatus'

/** Progress line for a request to the AI worker: which step the GPU is on and for how long. */
export function WorkerProgress({ active, fallback }: { active: boolean; fallback: string }) {
  const { status, seconds } = useWorkerStatus(active)
  if (!active) return null
  const { text, step } = describeWorkerStatus(status, fallback)
  return (
    <div className="worker-progress" role="status" aria-live="polite">
      <div className="progress-heading">
        <strong>{text}…</strong>
        <small>{seconds}s</small>
      </div>
      <progress max={3} value={step > 0 ? step : undefined} aria-label={text} />
      {step > 0 && <small>Step {step} of 3</small>}
    </div>
  )
}
