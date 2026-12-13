import { useEffect, useRef, useState } from 'react'
import type { BatchProgress, GPU, Job } from '../types'

/** Live feed from /api/ws: active jobs + a small recent window, GPU
 * telemetry, batch progress. Reconnects automatically on drop/close
 * (including an auth-related close, code 4401). */
export function useLiveQueue() {
  const [gpu, setGPU] = useState<GPU>({ online: false })
  const [jobs, setJobs] = useState<Job[]>([])
  const [batchProgress, setBatchProgress] = useState<BatchProgress>(null)
  const [connected, setConnected] = useState(false)

  const socketRef = useRef<WebSocket | undefined>(undefined)

  useEffect(() => {
    let stopped = false
    let timer: ReturnType<typeof setTimeout>

    function connect() {
      if (stopped) return

      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const socket = new WebSocket(`${protocol}//${window.location.host}/api/ws`)
      socketRef.current = socket

      socket.onopen = () => {
        if (!stopped) setConnected(true)
      }

      socket.onmessage = event => {
        if (stopped) return

        try {
          const message = JSON.parse(event.data)

          if (message.type === 'snapshot') {
            setJobs(message.jobs)
            setBatchProgress(message.batch_progress || null)
            setGPU(message.gpu)
          }
        } catch {
          console.warn('Invalid WebSocket message')
        }
      }

      socket.onerror = () => {
        socket.close()
      }

      socket.onclose = () => {
        if (stopped) return

        setConnected(false)
        timer = setTimeout(connect, 2000)
      }
    }

    connect()

    return () => {
      stopped = true
      clearTimeout(timer)
      socketRef.current?.close()
    }
  }, [])

  return { gpu, jobs, batchProgress, connected }
}
