import { UserRound } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { Settings } from '../types'
import { listPersonas, personaLabel, type Persona } from '../services/personas'

/** Pick the saved character for this prompt. Creating and editing characters happens in the Personas tab. */
export function PersonaPanel({ settings, change, onInsert, onManage }: {
  settings: Settings
  change: <K extends keyof Settings>(key: K, value: Settings[K]) => void
  onInsert: (placeholder: string) => void
  onManage: () => void
}) {
  const [personas, setPersonas] = useState<Persona[]>([])
  useEffect(() => {
    const controller = new AbortController()
    listPersonas(controller.signal).then(items => { if (!controller.signal.aborted) setPersonas(items) }).catch(() => { /* older backend: no personas */ })
    return () => controller.abort()
  }, [])

  const current = personas.find(p => p.id === settings.persona) ?? null

  return (
    <details className="tool-row persona-panel" open={!!current || undefined}>
      <summary><UserRound size={16}/> Persona{current && <span className="badge">{current.name}</span>}</summary>
      <div className="tool-body">
        <label>Character
          <select value={settings.persona ?? ''} onChange={e => change('persona', e.target.value || null)}>
            <option value="">None</option>
            {personas.map(p => <option key={p.id} value={p.id}>{personaLabel(p)}</option>)}
          </select>
        </label>
        {current && <>
          <div className="import-actions">
            <button type="button" className="secondary" onClick={() => onInsert('{identity}')}>Insert {'{identity}'}</button>
            {current.body && <button type="button" className="secondary" onClick={() => onInsert('{body}')}>Insert {'{body}'}</button>}
            {current.outfit && <button type="button" className="secondary" onClick={() => onInsert('{outfit}')}>Insert {'{outfit}'}</button>}
          </div>
          {current.avoid && <small className="field-hint">Do not write: {current.avoid}</small>}
          {current.seeds.length > 0 && <small className="field-hint">Best seeds: {current.seeds.join(', ')}</small>}
        </>}
        <div className="import-actions">
          <button type="button" className="ghost" onClick={onManage}>Manage personas</button>
        </div>
        <small className="field-hint">
          Write the scene only (pose, light, place) and put <code>{'{identity}'}</code>, <code>{'{body}'}</code> and <code>{'{outfit}'}</code> where
          the character goes: they are replaced when the job is queued.
        </small>
      </div>
    </details>
  )
}
