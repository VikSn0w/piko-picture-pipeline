import { ImagePlus, UserRound } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { listReferences, referenceImageUrl, uploadReference, type StoredReference } from '../services/references'
import { apiErrorMessage } from '../services/revisions'

const SHOWN = 8

/**
 * Klein only: pick a stored image of the person to keep. The prompt then says "The same woman, now in …".
 * References are the private images of the "Start from an image" panel (20 per user).
 */
export function CharacterPanel({ value, onChange, disabled, title = 'Character', note = '(keeps the same person)', hint }: {
  value: string | null
  onChange: (id: string | null) => void
  disabled: boolean
  title?: string
  note?: string
  hint?: string
}) {
  const input = useRef<HTMLInputElement>(null)
  const [items, setItems] = useState<StoredReference[]>([])
  const [problem, setProblem] = useState('')
  const [pending, setPending] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    void listReferences(controller.signal)
      .then(list => { if (!controller.signal.aborted) setItems(list) })
      .catch(() => { /* the picker simply stays empty */ })
    return () => controller.abort()
  }, [value])

  async function add(file: File) {
    setProblem('')
    setPending(true)
    try {
      onChange((await uploadReference(file)).id)
    } catch (reason) {
      setProblem(apiErrorMessage(reason, 'Could not add this image.'))
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="field character-panel">
      <label><UserRound size={14} aria-hidden="true"/> {title} <small>{note}</small></label>
      <ul className="character-list">
        <li>
          <button type="button" className={'character-none' + (value === null ? ' selected' : '')} aria-pressed={value === null}
            disabled={disabled} onClick={() => onChange(null)}>None</button>
        </li>
        {items.slice(0, SHOWN).map(item => (
          <li key={item.id}>
            <button type="button" className={value === item.id ? 'selected' : ''} aria-pressed={value === item.id}
              disabled={disabled} onClick={() => onChange(item.id)} aria-label={`Use this person (${item.width} by ${item.height})`}>
              <img src={referenceImageUrl(item.id)} alt="" loading="lazy"/>
            </button>
          </li>
        ))}
        <li>
          <button type="button" className="character-add" disabled={disabled || pending} onClick={() => input.current?.click()}
            aria-label="Add an image of the person" title="Add an image">
            <ImagePlus size={16}/>
          </button>
        </li>
      </ul>
      <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" hidden
        onChange={e => { const file = e.target.files?.[0]; e.target.value = ''; if (file) void add(file) }}/>
      {problem && <small role="alert" className="error">{problem}</small>}
      <small className="field-hint">
        {hint ?? 'A clear, front-facing picture of the face works best. Start the prompt with "The same woman…" and describe the new scene; hair, face and build carry over, though not every detail.'}
      </small>
    </div>
  )
}
