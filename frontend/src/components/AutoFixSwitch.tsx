import { useAutoFix } from '../services/autofix'

/** Off by default: the pass repaints each finished face once, which takes extra GPU time. Hidden when the server lacks it. */
export function AutoFixSwitch() {
  const autofix = useAutoFix()
  if (!autofix.available) return null
  return (
    <label className="autofix-switch">
      <input type="checkbox" checked={autofix.on} onChange={e => autofix.set(e.target.checked)}/>
      <span>
        <b>Fix faces automatically</b>
        <small>Repaints each face once when the image is done, as a separate image. Uses extra GPU time.</small>
      </span>
    </label>
  )
}
