import { useEffect, useState } from 'react'
import { Plus, X } from 'lucide-react'
import { fetchLoras } from '../services/loras'
import type { LoraSetting } from '../types'

export const MAX_LORAS = 4

/** Up to four LoRAs from ComfyUI's loras folder, each with a weight. */
export function LoraPicker({ value, onChange, disabled }: {
  value: LoraSetting[]
  onChange: (next: LoraSetting[]) => void
  disabled?: boolean
}) {
  const [available, setAvailable] = useState<string[]>([])

  useEffect(() => {
    const controller = new AbortController()
    void fetchLoras(controller.signal).then(names => {
      if (!controller.signal.aborted) setAvailable(names)
    }).catch(() => { /* No list: the picker simply offers nothing to add. */ })
    return () => controller.abort()
  }, [])

  const unused = available.filter(name => !value.some(lora => lora.name === name))
  const update = (index: number, patch: Partial<LoraSetting>) =>
    onChange(value.map((lora, i) => i === index ? { ...lora, ...patch } : lora))

  return (
    <div className="field lora-picker">
      <label>LoRA {value.length > 0 && <b>{value.length}</b>}</label>
      {value.map((lora, index) => (
        <div className="lora-row" key={lora.name}>
          <span title={lora.name}>{lora.name.replace(/\.safetensors$/, '')}</span>
          <input type="number" step={0.05} min={-2} max={2} value={lora.weight} aria-label={`Weight of ${lora.name}`}
            disabled={disabled} onChange={e => update(index, { weight: Number.isFinite(+e.target.value) ? +e.target.value : 1 })}/>
          <button type="button" title="Remove" aria-label={`Remove ${lora.name}`} disabled={disabled}
            onClick={() => onChange(value.filter((_, i) => i !== index))}><X size={14}/></button>
        </div>
      ))}
      {value.length < MAX_LORAS && unused.length > 0 && (
        <select value="" disabled={disabled} aria-label="Add a LoRA"
          onChange={e => e.target.value && onChange([...value, { name: e.target.value, weight: 0.8 }])}>
          <option value="">+ Add a LoRA…</option>
          {unused.map(name => <option key={name} value={name}>{name.replace(/\.safetensors$/, '')}</option>)}
        </select>
      )}
      {available.length === 0 && value.length === 0 && <small className="field-hint">No LoRA files found on the GPU machine.</small>}
      {value.length >= MAX_LORAS && <small className="field-hint"><Plus size={12}/> At most {MAX_LORAS} LoRAs per image.</small>}
    </div>
  )
}
