import { useEffect, useSyncExternalStore } from 'react'
import { api } from './api'

/** A finished video result is an MP4 file; everything else in the Gallery is a still image. */
export const isVideoFile = (image: string | null | undefined): boolean => !!image && image.toLowerCase().endsWith('.mp4')

export type VideoQuality = 'standard' | 'high' | 'max'
export type AnimateOptions = { prompt?: string; seconds: number; quality: VideoQuality; smooth: boolean; variations: number }

export async function requestAnimate(jobId: string, image: string, options: AnimateOptions): Promise<void> {
  await api(`generations/${encodeURIComponent(jobId)}/animate`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ image, seconds: options.seconds, quality: options.quality, smooth: options.smooth, variations: options.variations, ...(options.prompt?.trim() ? { prompt: options.prompt.trim() } : {}) }),
  })
}

/** Frames per second of the videos the server makes (Wan 2.2 14B): 16, or 32 with smooth motion (RIFE). */
export const videoFps = (smooth: boolean): number => (smooth ? 32 : 16)

/** Rough wait per clip, measured on the RTX 4090 (standard/high: about 20 + 16-20 s per second of video; max: see MAX_PER_SECOND). */
const MAX_PER_SECOND = 160
export function estimateSeconds(seconds: number, quality: VideoQuality, smooth: boolean): number {
  const perSecond = quality === 'max' ? MAX_PER_SECOND : quality === 'high' ? 20 : 16
  return 20 + seconds * perSecond + (smooth ? 10 : 0)
}

let available: boolean | null = null
const listeners = new Set<() => void>()
const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener) } }

/** Whether the server offers image-to-video (it needs the model files on the GPU machine); false until known. */
export function useVideoAvailable(): boolean {
  const value = useSyncExternalStore(subscribe, () => available === true)
  useEffect(() => {
    if (available !== null) return
    const controller = new AbortController()
    api('assisted/capabilities', { signal: controller.signal }).then((data: unknown) => {
      const feature = typeof data === 'object' && data !== null && 'video' in data ? data.video : null
      available = typeof feature === 'object' && feature !== null && 'enabled' in feature && feature.enabled === true
      listeners.forEach(listener => listener())
    }).catch(() => { /* signed out or an older server: no Animate button */ })
    return () => controller.abort()
  }, [])
  return value
}
