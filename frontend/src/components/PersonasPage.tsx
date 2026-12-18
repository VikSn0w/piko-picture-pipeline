import { Copy, PawPrint, Plus, Trash2, Upload, UserRound } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Job } from '../types'
import {
  createPersona, deletePersona, listPersonas, personaLabel, PLACEHOLDERS, updatePersona,
  type Persona, type PersonaInput, type PersonaKind,
} from '../services/personas'
import { listReferences, referenceImageUrl, uploadReference, type StoredReference } from '../services/references'
import { apiErrorMessage } from '../services/revisions'
import { isVideoFile } from '../services/video'
import { promptGeneratorAvailable } from '../services/assisted'
import { draftPersona, queueCandidates, type Candidate } from '../services/personaCreator'
import { CandidatePicker, IdeaBox } from './PersonaCreator'

const EMPTY: Record<PersonaKind, PersonaInput> = {
  person: { name: '', kind: 'person', age: 30, identity: '', body: '', outfit: '', avoid: '', reference_id: null, seeds: [] },
  character: { name: '', kind: 'character', age: null, identity: '', body: '', outfit: '', avoid: '', reference_id: null, seeds: [] },
}
const MAX_RENDERS = 12
const MODEL_KEY = 'pony.persona.model'

const toInput = ({ id: _id, ...rest }: Persona): PersonaInput => rest

/** Manage saved characters: fictional adults and non-human characters (animals, mascots, creatures). */
export function PersonasPage({ jobs, onOpenViewer, onNotice, onUse }: {
  jobs: Job[]
  onOpenViewer: (image: string, job?: Job) => void
  onNotice: (message: string) => void
  onUse: (persona: Persona) => void
}) {
  const [personas, setPersonas] = useState<Persona[]>([])
  const [loaded, setLoaded] = useState(false)
  const [references, setReferences] = useState<StoredReference[]>([])
  const [editingId, setEditingId] = useState<string | null>(null) // null with a draft = a new persona
  const [draft, setDraft] = useState<PersonaInput | null>(null)
  const [seeds, setSeeds] = useState('')
  const [problem, setProblem] = useState('')
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [busy, setBusy] = useState(false)
  const upload = useRef<HTMLInputElement>(null)
  const [assistant, setAssistant] = useState(false)
  const [idea, setIdea] = useState('')
  const [drafting, setDrafting] = useState(false)
  const [confirmDraft, setConfirmDraft] = useState(false)
  const [candidates, setCandidates] = useState<Candidate[]>([])
  const [model, setModel] = useState(() => { try { return localStorage.getItem(MODEL_KEY) ?? 'lustify10' } catch { return 'lustify10' } })
  const [queuing, setQueuing] = useState(false)

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const items = await listPersonas(signal)
      if (!signal?.aborted) { setPersonas(items); setLoaded(true) }
      return items
    } catch (reason) {
      if (!signal?.aborted) { setLoaded(true); setProblem(apiErrorMessage(reason, 'Could not load the personas.')) }
      return []
    }
  }, [])
  const loadReferences = useCallback((signal?: AbortSignal) => {
    listReferences(signal ?? new AbortController().signal).then(items => { if (!signal?.aborted) setReferences(items) }).catch(() => { /* no references */ })
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    listPersonas(controller.signal)
      .then(items => { if (!controller.signal.aborted) { setPersonas(items); setLoaded(true) } })
      .catch((reason: unknown) => { if (!controller.signal.aborted) { setLoaded(true); setProblem(apiErrorMessage(reason, 'Could not load the personas.')) } })
    listReferences(controller.signal).then(items => { if (!controller.signal.aborted) setReferences(items) }).catch(() => { /* no references */ })
    promptGeneratorAvailable(controller.signal).then(on => { if (!controller.signal.aborted) setAssistant(on) }).catch(() => { /* older backend */ })
    return () => controller.abort()
  }, [])

  function edit(persona: Persona | null, kind: PersonaKind = 'person', copy = false) {
    setProblem(''); setConfirmDelete(false); setConfirmDraft(false); setCandidates([]); setIdea('')
    const next: PersonaInput = persona ? toInput(persona) : { ...EMPTY[kind] }
    if (persona && copy) next.name = `${persona.name} copy`.slice(0, 60)
    setSeeds(next.seeds.join(', '))
    setEditingId(persona && !copy ? persona.id : null)
    setDraft(next)
  }

  const set = <K extends keyof PersonaInput>(key: K, value: PersonaInput[K]) => setDraft(d => (d ? { ...d, [key]: value } : d))

  async function save() {
    if (!draft) return
    setProblem('')
    const parsed = seeds.split(/[\s,]+/).filter(Boolean).map(Number)
    if (parsed.some(n => !Number.isInteger(n) || n < 0 || n > 2147483647)) { setProblem('Seeds: whole numbers from 0 to 2147483647, separated by commas'); return }
    const input: PersonaInput = { ...draft, name: draft.name.trim(), seeds: parsed, age: draft.kind === 'person' ? draft.age : null }
    setBusy(true)
    try {
      const saved = await (editingId ? updatePersona(editingId, input) : createPersona(input))
      const items = await load()
      const fresh = items.find(p => p.id === (saved?.id ?? editingId)) ?? null
      if (fresh) { setEditingId(fresh.id); setDraft(toInput(fresh)); setSeeds(fresh.seeds.join(', ')) }
      onNotice(editingId ? 'Persona saved' : 'Persona created')
    } catch (reason) {
      setProblem(apiErrorMessage(reason, 'Could not save the persona.'))
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    if (!editingId) return
    setBusy(true)
    try {
      await deletePersona(editingId)
      setDraft(null); setEditingId(null); setConfirmDelete(false)
      await load()
      onNotice('Persona deleted. Renders already made keep their prompt.')
    } catch (reason) {
      setProblem(apiErrorMessage(reason, 'Could not delete the persona.'))
    } finally {
      setBusy(false)
    }
  }

  const hasBlocks = !!draft && !!(draft.identity.trim() || draft.body.trim() || draft.outfit.trim())

  async function writeSheet() {
    if (!draft) return
    if (hasBlocks && !confirmDraft) { setConfirmDraft(true); return }
    setConfirmDraft(false); setDrafting(true); setProblem('')
    try {
      const sheet = await draftPersona(idea, draft.kind)
      setDraft(d => (d ? {
        ...d, name: d.name.trim() ? d.name : sheet.name, age: d.kind === 'person' ? (sheet.age ?? d.age) : null,
        identity: sheet.identity, body: sheet.body, outfit: sheet.outfit, avoid: sheet.avoid,
      } : d))
      onNotice('Sheet written: read it, change what you like, then generate the candidates.')
    } catch (reason) {
      setProblem(apiErrorMessage(reason, 'Could not write the sheet.'))
    } finally {
      setDrafting(false)
    }
  }

  async function makeCandidates() {
    if (!draft) return
    setQueuing(true); setProblem('')
    try {
      setCandidates(await queueCandidates(model, draft.kind, draft))
    } catch (reason) {
      setProblem(apiErrorMessage(reason, 'Could not queue the candidates.'))
    } finally {
      setQueuing(false)
    }
  }

  async function pickCandidate(job: Job, candidate: Candidate) {
    const image = job.images[0]
    if (!image) return
    setProblem('')
    try {
      const reply = await fetch(image)
      if (!reply.ok) throw new Error(`The picture could not be read (${reply.status})`)
      const created = await uploadReference(await reply.blob())
      loadReferences()
      set('reference_id', created.id)
      setSeeds(current => {
        const list = current.split(/[\s,]+/).filter(Boolean)
        return list.includes(String(candidate.seed)) ? current : [...list, String(candidate.seed)].join(', ')
      })
      onNotice('Reference chosen. Press Save to keep it.')
    } catch (reason) {
      setProblem(apiErrorMessage(reason, 'Could not use that picture.'))
    }
  }

  async function addReference(file: File | undefined) {
    if (!file) return
    setProblem('')
    try {
      const created = await uploadReference(file)
      loadReferences()
      set('reference_id', created.id)
    } catch (reason) {
      setProblem(apiErrorMessage(reason, 'Could not upload the image.'))
    }
  }

  const current = personas.find(p => p.id === editingId) ?? null
  const renders = current
    ? jobs.filter(j => j.settings.persona === current.id && j.state === 'completed' && j.images[0] && !isVideoFile(j.images[0])).slice(0, MAX_RENDERS)
    : []
  const isPerson = draft?.kind === 'person'

  return (
    <div className="personas-page">
      <section className="personas-list" aria-label="Saved personas">
        <div className="personas-head">
          <h2>Personas</h2>
          <div className="import-actions">
            <button type="button" className="secondary" onClick={() => edit(null, 'person')}><UserRound size={14}/> New adult</button>
            <button type="button" className="secondary" onClick={() => edit(null, 'character')}><PawPrint size={14}/> New character</button>
          </div>
        </div>
        {loaded && personas.length === 0 && (
          <p className="edit-hint">No personas yet. An <b>adult</b> is a fictional person (18 or more); a <b>character</b> is non-human:
            an animal, a mascot, a creature. Both give you text blocks to reuse in every scene.</p>
        )}
        <ul className="persona-cards">
          {personas.map(p => (
            <li key={p.id}>
              <button type="button" className={'persona-card' + (p.id === editingId ? ' selected' : '')} onClick={() => edit(p)}>
                {p.reference_id
                  ? <img src={referenceImageUrl(p.reference_id)} alt="" loading="lazy"/>
                  : <span className="thumb-missing">{p.kind === 'character' ? <PawPrint size={18}/> : <UserRound size={18}/>}</span>}
                <span className="persona-card-text">
                  <strong>{p.name}</strong>
                  <small>{p.kind === 'character' ? 'Character' : `Adult · ${p.age}`}</small>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="persona-editor" aria-label="Persona editor">
        {!draft && <p className="edit-hint">Choose a persona, or create one.</p>}
        {draft && <div className="persona-form">
          <h2>{editingId ? draft.name || 'Persona' : draft.kind === 'character' ? 'New character' : 'New adult persona'}</h2>
          <div className="segmented" role="radiogroup" aria-label="Kind">
            {(['person', 'character'] as const).map(kind => (
              <label key={kind}>
                <input type="radio" name="persona-kind" checked={draft.kind === kind}
                  onChange={() => setDraft(d => (d ? { ...d, kind, age: kind === 'person' ? (d.age ?? 30) : null } : d))}/>
                <span>{kind === 'person' ? 'Adult person' : 'Non-human character'}</span>
              </label>
            ))}
          </div>
          <small className="field-hint">
            {isPerson ? 'A fictional adult: the age is 18 or more.' : 'An animal, mascot, robot or creature. Anything with a human form is an adult person.'}
          </small>
          {assistant && !editingId && <IdeaBox idea={idea} onIdea={setIdea} busy={drafting} confirming={confirmDraft}
            onDraft={() => void writeSheet()} onKeep={() => setConfirmDraft(false)}/>}
          <label>Name<input value={draft.name} maxLength={60} onChange={e => set('name', e.target.value)}/></label>
          {isPerson && <label>Age (18 or more)
            <input type="number" min={18} max={120} value={draft.age ?? ''} onChange={e => set('age', e.target.value === '' ? null : Number(e.target.value))}/></label>}
          <label>{isPerson ? 'Identity: face, hair, eyes, marks, jewellery, make-up' : 'Identity: species, face, fur or skin, eyes, marks, accessories'}
            <textarea rows={5} maxLength={3000} value={draft.identity} onChange={e => set('identity', e.target.value)}/></label>
          <label>{isPerson ? 'Body: build and details' : 'Body: size, proportions, posture'}
            <textarea rows={4} maxLength={3000} value={draft.body} onChange={e => set('body', e.target.value)}/></label>
          <label>Outfit: what is always worn (armour, cape, bow…)
            <textarea rows={3} maxLength={3000} value={draft.outfit} onChange={e => set('outfit', e.target.value)}/></label>
          <label>Never write (a reminder, not a filter)
            <textarea rows={2} maxLength={1000} value={draft.avoid} onChange={e => set('avoid', e.target.value)}/></label>
          <label>Best seeds<input value={seeds} placeholder="4242, 7777" onChange={e => setSeeds(e.target.value)}/></label>

          <CandidatePicker jobs={jobs} candidates={candidates} model={model} busy={queuing} ready={!!draft.identity.trim()}
            onModel={next => { setModel(next); try { localStorage.setItem(MODEL_KEY, next) } catch { /* private mode */ } }}
            onGenerate={() => void makeCandidates()} onPick={(job, candidate) => void pickCandidate(job, candidate)}/>

          <fieldset className="persona-reference">
            <legend>Reference image</legend>
            <div className="persona-reference-grid">
              <button type="button" className={'reference-choice' + (draft.reference_id === null ? ' selected' : '')} onClick={() => set('reference_id', null)}>None</button>
              {references.map(r => (
                <button key={r.id} type="button" className={'reference-choice' + (draft.reference_id === r.id ? ' selected' : '')}
                  aria-label="Use this reference" aria-pressed={draft.reference_id === r.id} onClick={() => set('reference_id', r.id)}>
                  <img src={referenceImageUrl(r.id)} alt="" loading="lazy"/>
                </button>
              ))}
              <button type="button" className="reference-choice" onClick={() => upload.current?.click()}><Upload size={14}/> Upload</button>
              <input ref={upload} type="file" accept="image/png,image/jpeg,image/webp" hidden
                onChange={e => { void addReference(e.target.files?.[0]); e.target.value = '' }}/>
            </div>
            <small className="field-hint">The approved picture of this character. It does not change the prompt by itself.</small>
          </fieldset>

          <small className="field-hint">
            In a scene, write pose, light and place, and put {PLACEHOLDERS.map((p, i) => <span key={p}>{i > 0 && ', '}<code>{p}</code></span>)} where
            the character goes: they are replaced when the job is queued.
          </small>

          <div className="import-actions">
            <button type="button" className="primary" disabled={busy || !draft.name.trim() || (isPerson && (draft.age ?? 0) < 18)} onClick={() => void save()}>Save</button>
            {current && <button type="button" className="secondary" onClick={() => onUse(current)}>Use in Create</button>}
            {current && <button type="button" className="ghost" onClick={() => edit(current, current.kind, true)}><Copy size={14}/> Duplicate</button>}
            {current && !confirmDelete && <button type="button" className="ghost danger" onClick={() => setConfirmDelete(true)}><Trash2 size={14}/> Delete</button>}
            {current && confirmDelete && <>
              <button type="button" className="ghost danger" disabled={busy} onClick={() => void remove()}>Delete {current.name}?</button>
              <button type="button" className="ghost" onClick={() => setConfirmDelete(false)}>Keep</button>
            </>}
          </div>
          {problem && <small role="alert" className="error">{problem}</small>}
        </div>}
        {!draft && problem && <small role="alert" className="error">{problem}</small>}

        {current && renders.length > 0 && <div className="persona-renders">
          <h3>Recent renders with {personaLabel(current)}</h3>
          <ul>
            {renders.map(job => (
              <li key={job.id}>
                <button type="button" className="job-thumb" aria-label="Open this render" onClick={() => onOpenViewer(job.images[0] ?? '', job)}>
                  <img src={`/api/generations/${encodeURIComponent(job.id)}/thumbnail?${new URLSearchParams({ image: job.images[0] ?? '' })}`} alt="" loading="lazy"/>
                </button>
              </li>
            ))}
          </ul>
        </div>}
        {draft && <button type="button" className="ghost persona-new" onClick={() => { setDraft(null); setEditingId(null) }}><Plus size={14} style={{ rotate: '45deg' }}/> Close</button>}
      </section>
    </div>
  )
}
