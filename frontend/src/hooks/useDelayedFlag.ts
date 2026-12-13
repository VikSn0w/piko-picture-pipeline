import { useEffect, useState } from 'react'

/** `true` only after `condition` has held for `ms` without a break: short blips never show anything. */
export function useDelayedFlag(condition: boolean, ms: number): boolean {
  const [flag, setFlag] = useState(false)
  useEffect(() => {
    if (!condition) { const reset = setTimeout(() => setFlag(false), 0); return () => clearTimeout(reset) }
    const timer = setTimeout(() => setFlag(true), ms)
    return () => clearTimeout(timer)
  }, [condition, ms])
  return flag
}
