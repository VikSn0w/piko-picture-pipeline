import { Copy } from 'lucide-react'
import { useState } from 'react'
import type { Job } from '../types'
import { checkpointShort } from '../services/checkpoints'

const KEY = 'pony.viewer.info'
const readOpen = (): boolean => {
  try { return localStorage.getItem(KEY) !== '0' } catch { return true }
}

const KINDS: Record<string, string> = { upscale: 'Upscale', revision: 'Revision', edit: 'Edit', video: 'Video' }

/** What an image was made with: model, seed, size, sampling, LoRAs and the prompts (to read and copy). Open by default; the choice is remembered. */
export function ImageInfo({ job, onNotice }: { job: Job; onNotice: (message: string) => void }) {
  const [open, setOpen] = useState(readOpen)
  const s = job.settings
  const copy = (text: string, what: string) => {
    void navigator.clipboard?.writeText(text).then(() => onNotice(`${what} copied`), () => onNotice('Could not copy'))
  }
  const rows: [string, string][] = []
  const add = (label: string, value: string | number | null | undefined) => {
    if (value !== null && value !== undefined && value !== '') rows.push([label, String(value)])
  }
  add('Model', s.model ? checkpointShort(s.model) : null)
  add('Size', s.width && s.height ? `${s.width}×${s.height}` : null)
  add('Seed', s.seed)
  add('Steps', s.steps)
  add('CFG', s.cfg)
  add('Sampler', s.sampler ? `${s.sampler}${s.scheduler ? ` / ${s.scheduler}` : ''}` : null)
  add('Clip skip', s.clip_skip)
  add('Batch', s.batch && s.batch > 1 ? s.batch : null)
  add('Hires', s.hires ? `×${s.hires.scale}, denoise ${s.hires.denoise}` : null)
  add('LoRA', s.loras?.length ? s.loras.map(l => `${l.name} (${l.weight})`).join(', ') : null)
  add('Type', KINDS[job.kind ?? ''] ?? null)
  add('Upscale', job.scale ? `×${job.scale}` : null)
  add('Created', job.created ? new Date(job.created * 1000).toLocaleString() : null)
  add('Time', job.elapsed_seconds ? `${Math.round(job.elapsed_seconds)} s` : null)
  const scene = s.scene && s.scene !== s.prompt ? s.scene : null

  return (
    <details className="image-info" open={open} onToggle={e => {
      const next = e.currentTarget.open
      setOpen(next)
      try { localStorage.setItem(KEY, next ? '1' : '0') } catch { /* private mode */ }
    }}>
      <summary>Details</summary>
      <dl>
        {rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      {s.seed !== null && s.seed !== undefined && (
        <button type="button" className="ghost" onClick={() => copy(String(s.seed), 'Seed')}><Copy size={14}/> Copy seed</button>
      )}
      {scene && <>
        <h4>Scene (as written)</h4>
        <p className="info-text">{scene}</p>
      </>}
      {s.prompt && <>
        <h4>Prompt{scene ? ' (expanded)' : ''}</h4>
        <p className="info-text">{s.prompt}</p>
        <button type="button" className="ghost" onClick={() => copy(s.prompt, 'Prompt')}><Copy size={14}/> Copy prompt</button>
      </>}
      {s.negative && <>
        <h4>Negative prompt</h4>
        <p className="info-text">{s.negative}</p>
        <button type="button" className="ghost" onClick={() => copy(s.negative, 'Negative prompt')}><Copy size={14}/> Copy negative</button>
      </>}
    </details>
  )
}
