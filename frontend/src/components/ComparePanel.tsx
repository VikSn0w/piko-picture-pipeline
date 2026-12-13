import { Columns3 } from 'lucide-react'
import { useState } from 'react'
import { CHECKPOINTS } from '../services/checkpoints'

/** Same prompt and seed on several checkpoints, each with its own recommended steps and sampler. */
export function ComparePanel({ model, disabled, onCompare }: {
  model: string
  disabled: boolean
  onCompare: (models: string[]) => void
}) {
  const [chosen, setChosen] = useState<string[]>([])
  const toggle = (id: string) => setChosen(current => current.includes(id) ? current.filter(m => m !== id) : [...current, id].slice(-4))
  return (
    <details className="tool-row compare-panel">
      <summary><Columns3 size={16}/> Compare models</summary>
      <div className="tool-body">
        <ul className="compare-list">
          {CHECKPOINTS.map(c => (
            <li key={c.id}>
              <label><input type="checkbox" checked={chosen.includes(c.id)} onChange={() => toggle(c.id)}/>
                {c.short}{c.id === model && <small> · current</small>}</label>
            </li>
          ))}
        </ul>
        <button type="button" className="secondary" disabled={disabled || chosen.length < 2} onClick={() => onCompare(chosen)}>
          {chosen.length < 2 ? 'Pick 2 to 4 models' : `Generate on ${chosen.length} models`}
        </button>
        <small className="field-hint">
          One image per model, same prompt and seed, each with its own recommended settings. LoRAs and hires are left out.
          They land together in the Gallery, grouped under the prompt.
        </small>
      </div>
    </details>
  )
}
