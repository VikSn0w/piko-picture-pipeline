import { useId, type CSSProperties } from 'react'

/** A labelled slider whose track is filled up to the current value. */
export function Range({ label, value, min, max, step = 1, format, disabled, onChange }: {
  label: string
  value: number
  min: number
  max: number
  step?: number
  format?: (value: number) => string
  disabled?: boolean
  onChange: (value: number) => void
}) {
  const id = useId()
  const fill = max > min ? Math.min(100, Math.max(0, ((value - min) / (max - min)) * 100)) : 0
  return (
    <div className="field">
      <div className="field-head">
        <label htmlFor={id}>{label}</label>
        <output htmlFor={id}>{format ? format(value) : value}</output>
      </div>
      <input id={id} type="range" min={min} max={max} step={step} value={value} disabled={disabled}
        style={{ '--fill': `${fill}%` } as CSSProperties} onChange={e => onChange(+e.target.value)}/>
    </div>
  )
}
