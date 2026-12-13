import { useEffect, useSyncExternalStore } from 'react'
import { api } from './api'

/**
 * Optional automatic face pass after a generation. It spends extra GPU time, so it is off until switched on, the choice is
 * per device, and the switch only exists when the server offers the feature (it needs the Image Masker).
 */
const KEY = 'piko.autofix'
const listeners = new Set<() => void>()
let available: boolean | null = null
let on = (() => { try { return localStorage.getItem(KEY) === '1' } catch { return false } })()

const emit = () => listeners.forEach(listener => listener())
const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener) } }

export function setAutoFix(next: boolean) {
  on = next
  try { localStorage.setItem(KEY, next ? '1' : '0') } catch { /* private mode: it lasts until reload */ }
  emit()
}

export function useAutoFix(): { available: boolean; on: boolean; active: boolean; set: (next: boolean) => void } {
  const isAvailable = useSyncExternalStore(subscribe, () => available === true)
  const isOn = useSyncExternalStore(subscribe, () => on)
  useEffect(() => {
    if (available !== null) return
    const controller = new AbortController()
    api('assisted/capabilities', { signal: controller.signal }).then((data: unknown) => {
      const feature = typeof data === 'object' && data !== null && 'auto_fix' in data ? data.auto_fix : null
      available = typeof feature === 'object' && feature !== null && 'enabled' in feature && feature.enabled === true
      emit()
    }).catch(() => { /* not signed in or older server: the switch just stays hidden */ })
    return () => controller.abort()
  }, [])
  return { available: isAvailable, on: isOn, active: isAvailable && isOn, set: setAutoFix }
}
