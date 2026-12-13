import { useEffect, useState } from 'react'
import { fetchWorkerStatus } from '../services/workerStatus'
import type { WorkerStatus } from '../services/workerStatus'

const POLL_MS = 700

/** Polls the AI worker status while `active`; also counts the seconds since it became active. */
export function useWorkerStatus(active: boolean): { status: WorkerStatus | null; seconds: number } {
  const [status, setStatus] = useState<WorkerStatus | null>(null)
  const [seconds, setSeconds] = useState(0)

  useEffect(() => {
    if (!active) return
    const controller = new AbortController()
    const started = Date.now()
    let timer: ReturnType<typeof setTimeout> | undefined
    const tick = async () => {
      setSeconds(Math.floor((Date.now() - started) / 1000))
      try {
        const next = await fetchWorkerStatus(controller.signal)
        if (!controller.signal.aborted) setStatus(next)
      } catch {
        // Status is cosmetic: a failed poll must never disturb the request it describes.
      }
      if (!controller.signal.aborted) timer = setTimeout(() => void tick(), POLL_MS)
    }
    void tick()
    return () => {
      controller.abort()
      if (timer) clearTimeout(timer)
      setStatus(null)
      setSeconds(0)
    }
  }, [active])

  return { status, seconds }
}
