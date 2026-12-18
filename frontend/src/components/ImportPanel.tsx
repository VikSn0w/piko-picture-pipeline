import { FileJson } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { checkpointShort } from '../services/checkpoints'
import { IMPORT_EXAMPLE, IMPORT_MAX_JOBS, parseImport, type ImportJob } from '../services/importJobs'
import { fetchLoras } from '../services/loras'
import { listPersonas, type Persona } from '../services/personas'
import { randomSeed } from '../services/seedMode'

/** Several generations from one JSON text: paste it or drop a .json file, check it row by row, queue the valid rows. */
export function ImportPanel({ disabled, onImport }: { disabled: boolean; onImport: (jobs: ImportJob[]) => Promise<void> }) {
  const [text, setText] = useState('')
  const [loras, setLoras] = useState<ReadonlySet<string> | null>(null)
  const [sending, setSending] = useState(false)
  const [personas, setPersonas] = useState<Persona[]>([])

  useEffect(() => {
    const controller = new AbortController()
    fetchLoras(controller.signal).then(names => { if (!controller.signal.aborted) setLoras(new Set(names)) }).catch(() => { /* the server checks them anyway */ })
    return () => controller.abort()
  }, [])

  /** Personas change while the page stays open (the Persona panel): read them again each time this panel is opened. */
  function refreshPersonas() {
    listPersonas().then(setPersonas).catch(() => { /* older backend */ })
  }

  const result = useMemo(() => parseImport(text, loras, randomSeed, personas), [text, loras, personas])
  const valid = result.rows.flatMap(row => (row.job ? [row.job] : []))
  const broken = result.rows.length - valid.length

  async function send() {
    setSending(true)
    try { await onImport(valid); setText('') } finally { setSending(false) }
  }

  return (
    <details className="tool-row import-panel" onToggle={e => { if (e.currentTarget.open) refreshPersonas() }}>
      <summary><FileJson size={16}/> Import from JSON{result.rows.length > 0 && <span className="badge">{result.rows.length}</span>}</summary>
      <div className="tool-body">
        <textarea className="import-text" aria-label="Jobs as JSON" spellCheck={false} placeholder={'{ "seed": "random", "jobs": [ … ] }'}
          value={text} onChange={e => setText(e.target.value)}
          onDragOver={e => e.preventDefault()}
          onDrop={e => {
            const file = e.dataTransfer.files[0]
            if (!file) return
            e.preventDefault()
            void file.text().then(setText)
          }}/>
        <div className="import-actions">
          <label className="secondary file-button">Choose a .json file
            <input type="file" accept=".json,application/json" className="sr-only"
              onChange={e => { const file = e.target.files?.[0]; if (file) void file.text().then(setText); e.target.value = '' }}/>
          </label>
          <button type="button" className="ghost" onClick={() => setText(IMPORT_EXAMPLE)}>Example</button>
        </div>
        {result.problem && <small role="alert" className="error">{result.problem}</small>}
        {result.rows.length > 0 && (
          <>
            <small>
              Seed: {result.seedMode === 'same' ? `same for all (${result.sharedSeed})` : 'random, different for each job'}
              {' · '}{valid.length} of {result.rows.length} ready{broken > 0 && `, ${broken} with problems`}
            </small>
            <ol className="import-rows">
              {result.rows.map(row => (
                <li key={row.index} className={row.job ? '' : 'bad'}>
                  <span className="num">{row.index + 1}</span>
                  {row.job
                    ? <span><b>{checkpointShort(row.job.model)}</b> · {row.job.width}×{row.job.height} · {row.job.prompt.slice(0, 70)}{row.job.prompt.length > 70 ? '…' : ''}</span>
                    : <span role="alert">{row.errors.join('; ')}</span>}
                </li>
              ))}
            </ol>
            <button type="button" className="secondary" disabled={disabled || sending || valid.length === 0} onClick={() => void send()}>
              {sending ? 'Queuing…' : broken > 0 ? `Queue the ${valid.length} valid jobs` : `Queue ${valid.length} jobs`}
            </button>
          </>
        )}
        <small className="field-hint">
          A list of jobs, or an object with <code>"seed": "random"</code> (default) or <code>"same"</code> (optionally <code>"seed_value"</code>) and <code>"jobs"</code>.
          Each job: <code>prompt</code> (required), <code>model</code>, <code>negative</code>, <code>width</code>, <code>height</code>, <code>steps</code>,
          <code>cfg</code>, <code>sampler</code>, <code>scheduler</code>, <code>seed</code>, <code>clip_skip</code>, <code>loras</code>, <code>hires</code>, <code>persona</code> (a saved character's name or id; also allowed at the top; the prompt then uses <code>{'{identity}'}</code> / <code>{'{body}'}</code>).
          Missing values take the model's recommended ones. Up to {IMPORT_MAX_JOBS} jobs.
        </small>
      </div>
    </details>
  )
}
