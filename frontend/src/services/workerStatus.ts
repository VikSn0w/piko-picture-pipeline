import { api } from './api'

export type WorkerPhase = 'idle' | 'waiting' | 'freeing' | 'loading' | 'running' | 'working'
export type WorkerOperation = 'propose' | 'evaluate' | 'refine' | 'persona' | 'segment'

export type WorkerStatus = { phase: WorkerPhase; operation: WorkerOperation | null }

const PHASES: readonly unknown[] = ['idle', 'waiting', 'freeing', 'loading', 'running', 'working']
const OPERATIONS: readonly unknown[] = ['propose', 'evaluate', 'refine', 'persona', 'segment']

/** What the AI worker is doing now; null when the answer is not in the expected shape (older backend). */
export async function fetchWorkerStatus(signal: AbortSignal): Promise<WorkerStatus | null> {
  const data: unknown = await api('assisted/status', { signal })
  if (data === null || typeof data !== 'object') return null
  const { phase, operation } = data as Record<string, unknown>
  if (!PHASES.includes(phase)) return null
  return {
    phase: phase as WorkerPhase,
    operation: OPERATIONS.includes(operation) ? operation as WorkerOperation : null,
  }
}

const MODEL: Record<WorkerOperation, { loading: string; running: string }> = {
  propose: { loading: 'Loading the language model', running: 'Writing your prompt' },
  refine: { loading: 'Loading the language model', running: 'Editing the prompt' },
  persona: { loading: 'Loading the language model', running: 'Writing the character sheet' },
  evaluate: { loading: 'Loading the vision model', running: 'Looking at the image' },
  segment: { loading: 'Loading SAM 3', running: 'Finding the object' },
}

/** Steps of a leased call once it holds the GPU: free ComfyUI's memory, load the model, run it. */
export function describeWorkerStatus(status: WorkerStatus | null, fallback: string): { text: string; step: number } {
  const model = MODEL[status?.operation ?? 'propose']
  switch (status?.phase) {
    case 'waiting': return { text: 'Waiting for the GPU', step: 0 }
    case 'freeing': return { text: 'Freeing GPU memory (unloading image models)', step: 1 }
    case 'loading': return { text: model.loading, step: 2 }
    case 'running': return { text: model.running, step: 3 }
    case 'working': return { text: 'Working on the GPU', step: 2 }
    default: return { text: fallback, step: 0 }
  }
}
