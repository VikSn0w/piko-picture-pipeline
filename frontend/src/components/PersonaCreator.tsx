import { Sparkles } from 'lucide-react'
import { CHECKPOINTS } from '../services/checkpoints'
import { CANDIDATES, type Candidate } from '../services/personaCreator'
import type { Job } from '../types'

/** Start a persona from one sentence: the assistant writes the blocks, which stay editable. */
export function IdeaBox({ idea, onIdea, busy, confirming, onDraft, onKeep }: {
  idea: string
  onIdea: (idea: string) => void
  busy: boolean
  /** The blocks already have text: the next press replaces it. */
  confirming: boolean
  onDraft: () => void
  onKeep: () => void
}) {
  return (
    <div className="persona-idea">
      <label>Start from an idea
        <textarea rows={2} maxLength={600} value={idea} placeholder="a kitten knight in silver armour with a pink bow"
          onChange={e => onIdea(e.target.value)}/>
      </label>
      <div className="import-actions">
        <button type="button" className="secondary" disabled={busy || !idea.trim()} onClick={onDraft}>
          <Sparkles size={14}/> {busy ? 'Writing the sheet…' : confirming ? 'Replace what I wrote' : 'Write the sheet'}
        </button>
        {confirming && <button type="button" className="ghost" onClick={onKeep}>Keep it</button>}
      </div>
      <small className="field-hint">
        The language model fills the fields below; you can change every word. It can take up to a minute (the GPU frees its memory first)
        and waits for the image queue to be empty. Adults and non-human characters only.
      </small>
    </div>
  )
}

/** Four pictures of the character on the model of your choice; the one you pick becomes the reference image. */
export function CandidatePicker({ jobs, candidates, model, onModel, busy, ready, onGenerate, onPick }: {
  jobs: Job[]
  candidates: Candidate[]
  model: string
  onModel: (model: string) => void
  busy: boolean
  ready: boolean
  onGenerate: () => void
  onPick: (job: Job, candidate: Candidate) => void
}) {
  return (
    <fieldset className="persona-candidates">
      <legend>Candidates</legend>
      <div className="persona-candidates-controls">
        <label>Model
          <select value={model} onChange={e => onModel(e.target.value)}>
            {CHECKPOINTS.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </label>
        <button type="button" className="secondary" disabled={busy || !ready} onClick={onGenerate}>
          {busy ? 'Queuing…' : `Generate ${CANDIDATES} candidates`}
        </button>
      </div>
      <small className="field-hint">
        {ready ? 'Four pictures with different seeds, using the identity, body and outfit above. Pick one: it becomes the reference image and its seed is kept.'
          : 'Write the identity first (or let the assistant write the sheet).'}
      </small>
      {candidates.length > 0 && (
        <ul className="candidate-grid">
          {candidates.map(candidate => {
            const job = jobs.find(j => j.id === candidate.id)
            const image = job?.state === 'completed' ? job.images[0] : undefined
            return (
              <li key={candidate.id}>
                {image && job
                  ? <button type="button" className="candidate" aria-label={`Use this picture (seed ${candidate.seed})`} onClick={() => onPick(job, candidate)}>
                      <img src={`/api/generations/${encodeURIComponent(job.id)}/thumbnail?${new URLSearchParams({ image })}`} alt="" loading="lazy"/>
                      <small>seed {candidate.seed}</small>
                    </button>
                  : <span className="candidate waiting">{job?.state === 'failed' ? 'Failed' : job ? 'Rendering…' : 'Queued…'}</span>}
              </li>
            )
          })}
        </ul>
      )}
    </fieldset>
  )
}
