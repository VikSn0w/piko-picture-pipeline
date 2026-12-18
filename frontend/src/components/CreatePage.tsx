import type { SeedMode } from '../services/seedMode'
import { Download, ListOrdered, RefreshCw, Sparkles } from 'lucide-react'
import type { Settings } from '../types'
import { AssistedPrompt } from './AssistedPrompt'
import { ReferencePanel } from './ReferencePanel'
import { CharacterPanel } from './CharacterPanel'
import { Logo } from './Logo'
import { RecipePanel } from './RecipePanel'
import { PersonaPanel } from './PersonaPanel'
import { AutoFixSwitch } from './AutoFixSwitch'
import { ComparePanel } from './ComparePanel'
import { ImportPanel } from './ImportPanel'
import type { ImportJob } from '../services/importJobs'
import { Range } from './Range'
import { CHECKPOINTS, checkpointName, checkpointParams, isCheckpointId, reusableSettings } from '../services/checkpoints'
import type { Reference } from '../services/references'
import { MAX_JOB_PIXELS, maxBatch, megapixels } from '../services/budget'
import { LoraPicker } from './LoraPicker'

const SIZES = [[1024, 1024], [832, 1216], [1216, 832], [1024, 1536], [1536, 1024]]
const SAMPLERS = ['euler', 'euler_ancestral', 'dpmpp_2m', 'dpmpp_2m_sde', 'dpmpp_sde', 'res_multistep']
const SCHEDULERS = ['normal', 'karras', 'simple', 'sgm_uniform']

export function CreatePage({
  settings, change, setSettings, preview, busy, queueMode, setQueueMode, seedMode, setSeedMode,
  prompts, error, generate, reference, denoise, setDenoise, onPickReference, onClearReference, onSelectReference, onCompare, onImport, onManagePersonas
}: {
  onManagePersonas: () => void
  onCompare: (models: string[]) => void
  onImport: (jobs: ImportJob[]) => Promise<void>
  settings: Settings
  change: <K extends keyof Settings>(key: K, value: Settings[K]) => void
  setSettings: React.Dispatch<React.SetStateAction<Settings>>
  preview?: string
  busy: boolean
  queueMode: boolean
  setQueueMode: (fn: (v: boolean) => boolean) => void
  seedMode: SeedMode
  setSeedMode: (mode: SeedMode) => void
  prompts: string[]
  error: string
  generate: () => void
  reference: Reference | null
  denoise: number
  setDenoise: (value: number) => void
  onPickReference: (file: File) => void
  onClearReference: () => void
  onSelectReference: (reference: Reference) => void
}) {
  const hiresScale = !reference && settings.hires ? settings.hires.scale : 1
  const resize = (width: number, height: number) =>
    setSettings(s => ({ ...s, width, height, batch: Math.min(s.batch, maxBatch(width, height, s.hires?.scale ?? 1)) }))
  const batchLimit = maxBatch(settings.width, settings.height, hiresScale)
  const used = megapixels(settings.width, settings.height, settings.batch, hiresScale)
  const setHires = (hires: Settings['hires']) =>
    setSettings(s => ({ ...s, hires, batch: Math.min(s.batch, maxBatch(s.width, s.height, hires?.scale ?? 1)) }))

  return (
    <div className="workspace">
      <section className="stage" aria-label="Canvas and prompt">
        <div className="canvas">
          {preview
            ? <img src={preview} alt="Generated artwork"/>
            : <div className="placeholder">
                <Logo size={56}/>
                <h3>Nothing generated yet</h3>
                <p>Describe an image below and press Generate. The result appears here.</p>
              </div>}
          {preview && <div className="canvas-actions">
            <a className="secondary" href={preview} download><Download size={15}/> Save image</a>
          </div>}
        </div>

        <div className="composer">
          <div className="composer-head">
            <label htmlFor="prompt">{queueMode ? 'Prompt queue, one per line' : 'Prompt'}</label>
            <button
              className={'ghost' + (queueMode ? ' selected' : '')}
              disabled={!!reference}
              title={reference ? 'Remove the reference image to queue several prompts' : undefined}
              onClick={() => setQueueMode(v => !v)}>
              <ListOrdered size={14}/>
              {queueMode ? 'Queue mode' : 'Single mode'}
            </button>
          </div>

          <textarea id="prompt" className="prompt"
            value={settings.prompt}
            placeholder={queueMode ? 'Enter one prompt per line…' : 'Describe the image…'}
            onChange={e => change('prompt', e.target.value)}
          />

          <details className="negative-field">
            <summary>Negative prompt{settings.negative.trim() && <span className="has-value" title="Has content"/>}</summary>
            <textarea aria-label="Negative prompt"
              value={settings.negative}
              onChange={e => change('negative', e.target.value)}
            />
          </details>

          <div className="composer-foot">
            <span className="model-chip">
              <b>{checkpointName(settings.model)}</b>
              {queueMode && ` · ${prompts.length} prompts, shared parameters`}
            </span>
            <button className="primary"
              disabled={busy || !settings.prompt.trim() || (queueMode && prompts.length * settings.batch > 100)}
              onClick={generate}>
              <Sparkles size={16}/>
              {busy ? 'Submitting…' : queueMode ? `Queue ${prompts.length * settings.batch} jobs` : reference ? 'Generate from image' : 'Generate'}
            </button>
          </div>
          {!reference && <AutoFixSwitch/>}
          {error && <p className="error" role="alert">{error}</p>}
        </div>

        {!queueMode && <div className="tools">
          <RecipePanel settings={settings} disabled={busy}
            onApply={recipe => setSettings(s => reusableSettings({ ...s, ...recipe.settings }).settings)}/>
          <PersonaPanel settings={settings} change={change} onManage={onManagePersonas}
            onInsert={placeholder => setSettings(s => ({ ...s, prompt: s.prompt ? `${s.prompt.trimEnd()} ${placeholder}` : placeholder }))}/>
          <ComparePanel model={settings.model} disabled={busy || !settings.prompt.trim()} onCompare={onCompare}/>
          <ImportPanel disabled={busy} onImport={onImport}/>
          <ReferencePanel reference={reference} denoise={denoise} setDenoise={setDenoise}
            busy={busy} onPick={onPickReference} onClear={onClearReference} onSelect={onSelectReference}/>
          <AssistedPrompt
            model={isCheckpointId(settings.model) ? settings.model : 'pony'}
            disabled={busy}
            onApply={applied => setSettings(s => ({ ...s, ...applied }))}
          />
        </div>}
      </section>

      <aside className="inspector" aria-label="Parameters">
        <details className="group" open>
          <summary>Model</summary>
          <div className="group-body">
            <div className="field">
              <label htmlFor="checkpoint">Checkpoint</label>
              <select id="checkpoint" value={settings.model} onChange={e => {
                const model = e.target.value
                // Each checkpoint has its own sensible steps, CFG and sampler (Z-Image Turbo breaks at CFG > 1).
                setSettings(s => ({ ...s, model, ...checkpointParams(model), ...(model === 'klein' ? {} : { character: null }) }))
              }}>
                {CHECKPOINTS.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
              {checkpointParams(settings.model) && <small className="field-hint">
                Choosing a checkpoint applies its recommended steps, CFG and sampler. You can still change them.
              </small>}
            </div>
            {settings.model === 'klein' && <CharacterPanel value={settings.character ?? null} disabled={busy}
              onChange={id => setSettings(s => ({ ...s, character: id }))}/>}
            <div className="field">
              <label htmlFor="sampler">Sampler</label>
              <select id="sampler" value={settings.sampler} onChange={e => change('sampler', e.target.value)}>
                {SAMPLERS.map(s => <option key={s}>{s}</option>)}
              </select>
            </div>
            <div className="field-row">
              <div className="field">
                <label htmlFor="scheduler">Scheduler</label>
                <select id="scheduler" value={settings.scheduler} onChange={e => change('scheduler', e.target.value)}>
                  {SCHEDULERS.map(s => <option key={s}>{s}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="clipskip">Clip skip</label>
                <select id="clipskip" value={settings.clip_skip ?? ''} disabled={settings.model === 'zimage'}
                  onChange={e => change('clip_skip', e.target.value === '' ? null : (+e.target.value === 2 ? 2 : 1))}>
                  <option value="">Default</option>
                  <option value="1">1</option>
                  <option value="2">2</option>
                </select>
              </div>
            </div>
          </div>
        </details>

        <details className="group" open>
          <summary>
            Size
            <span className="summary-value">
              {reference ? `${reference.width} × ${reference.height}` : `${settings.width} × ${settings.height}`}
            </span>
          </summary>
          <div className="group-body">
            {reference
              ? <small className="field-hint">The result keeps the size of the reference image.</small>
              : <>
                  <div className="presets" role="group" aria-label="Resolution presets">
                    {SIZES.map(([w, h]) => (
                      <button key={`${w}-${h}`} onClick={() => resize(w, h)}
                        className={settings.width === w && settings.height === h ? 'selected' : ''}>
                        {w} × {h}
                      </button>
                    ))}
                  </div>
                  <div className="field-row">
                    <div className="field">
                      <label htmlFor="width">Width</label>
                      <input id="width" type="number" step={8} min={512} max={2048}
                        value={settings.width} onChange={e => resize(+e.target.value, settings.height)}/>
                    </div>
                    <div className="field">
                      <label htmlFor="height">Height</label>
                      <input id="height" type="number" step={8} min={512} max={2048}
                        value={settings.height} onChange={e => resize(settings.width, +e.target.value)}/>
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor="batch">Batch size</label>
                    <input id="batch" type="number" min={1} max={batchLimit} value={settings.batch}
                      onChange={e => change('batch', Math.min(batchLimit, Math.max(1, +e.target.value || 1)))}/>
                    {settings.batch > 1 && (
                      <div className="segmented" role="radiogroup" aria-label="Seeds in a batch">
                        {([['different', 'Different seeds'], ['same', 'Same seed']] as const).map(([id, label]) => (
                          <label key={id}>
                            <input type="radio" name="seed-mode" checked={seedMode === id} onChange={() => setSeedMode(id)}/>
                            <span>{label}</span>
                          </label>
                        ))}
                      </div>
                    )}
                    <small className="field-hint">
                      {settings.batch > 1 && (seedMode === 'same'
                        ? 'One seed for the whole batch: one job, the images differ by position. Only the batch can be reproduced, not a single image.'
                        : 'Each image is its own job with its own seed, so each can be reproduced alone.')}
                      {settings.batch > 1 && <br/>}
                      {used.toFixed(1)} of {(MAX_JOB_PIXELS / 1e6).toFixed(1)} MP · max batch {batchLimit} at {settings.width} × {settings.height}
                      {hiresScale > 1 ? ` (hires ${hiresScale}×)` : ''}
                    </small>
                  </div>
                </>}
          </div>
        </details>

        <details className="group" open>
          <summary>
            Sampling
            <span className="summary-value">{settings.steps} steps · CFG {settings.cfg}</span>
          </summary>
          <div className="group-body">
            <Range label="Steps" value={settings.steps} min={4} max={60} onChange={v => change('steps', v)}/>
            <Range label="CFG" value={settings.cfg} min={1} max={15} step={0.5} onChange={v => change('cfg', v)}/>
          </div>
        </details>

        <details className="group" open={!!settings.hires || (settings.loras ?? []).length > 0 || undefined}>
          <summary>
            Refine
            <span className="summary-value">
              {[settings.hires && !reference ? `Hires ${settings.hires.scale}×` : '', (settings.loras ?? []).length ? `${(settings.loras ?? []).length} LoRA` : '']
                .filter(Boolean).join(' · ') || 'Off'}
            </span>
          </summary>
          <div className="group-body">
            <LoraPicker value={settings.loras ?? []} onChange={next => change('loras', next)} disabled={busy}/>
            {!reference && <>
              <label className="switch-row">
                <span>Hires fix<small>Second pass at a higher resolution</small></span>
                <input type="checkbox" className="switch" checked={!!settings.hires}
                  onChange={e => setHires(e.target.checked ? { scale: 1.5, denoise: 0.4 } : null)}/>
              </label>
              {settings.hires && <>
                <Range label="Upscale" value={settings.hires.scale} min={1.25} max={2} step={0.05}
                  format={v => `${v.toFixed(2)}×`} onChange={v => setHires({ ...settings.hires!, scale: v })}/>
                <Range label="Hires denoise" value={settings.hires.denoise} min={0.2} max={0.7} step={0.05}
                  format={v => v.toFixed(2)} onChange={v => setHires({ ...settings.hires!, denoise: v })}/>
              </>}
              {settings.model === 'lustify' && !settings.hires &&
                <small className="field-hint">Lustify is tuned for a hires pass (about 1.5× at 0.4); without it, hands and faces at a distance can look worse.</small>}
            </>}
          </div>
        </details>

        <details className="group" open>
          <summary>Seed<span className="summary-value">{settings.seed ?? 'Random'}</span></summary>
          <div className="group-body">
            <div className="field-row seed">
              <div className="field">
                <label htmlFor="seed" className="visually-hidden">Seed</label>
                <input id="seed" type="number" min={0} max={2147483647} placeholder="Random"
                  value={settings.seed ?? ''}
                  onChange={e => change('seed', e.target.value === '' ? null : +e.target.value)}/>
              </div>
              <button className="icon" title="Random seed" aria-label="Use a random seed" onClick={() => change('seed', null)}>
                <RefreshCw size={15}/>
              </button>
            </div>
          </div>
        </details>
      </aside>
    </div>
  )
}
