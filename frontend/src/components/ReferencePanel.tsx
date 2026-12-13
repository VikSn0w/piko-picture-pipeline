import { Range } from './Range'
import { ImagePlus, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import {
  REFERENCE_DENOISE, listReferences, referenceImageUrl, removeReference, type Reference, type StoredReference,
} from '../services/references'
import { apiErrorMessage } from '../services/revisions'

const RECENT = 8

export function ReferencePanel({ reference, denoise, setDenoise, busy, onPick, onClear, onSelect }: {
  reference: Reference | null
  denoise: number
  setDenoise: (value: number) => void
  busy: boolean
  onPick: (file: File) => void
  onClear: () => void
  onSelect: (reference: Reference) => void
}) {
  const input = useRef<HTMLInputElement>(null)
  const [stored, setStored] = useState<StoredReference[]>([])
  const [problem, setProblem] = useState('')

  // Reload when the current reference changes (uploaded, cleared or swapped).
  const currentId = reference?.id ?? null
  useEffect(() => {
    const controller = new AbortController()
    void listReferences(controller.signal)
      .then(items => { if (!controller.signal.aborted) setStored(items) })
      .catch(() => { /* Older backends: the panel works without the list. */ })
    return () => controller.abort()
  }, [currentId])

  async function discard(item: StoredReference) {
    setProblem('')
    try {
      await removeReference(item.id)
      setStored(items => items.filter(other => other.id !== item.id))
    } catch (reason) {
      setProblem(apiErrorMessage(reason, 'Could not delete this image.'))
    }
  }
  return (
    <details className="tool-row reference-panel" open={reference ? true : undefined}>
      <summary><ImagePlus size={16}/> Start from an image{reference && <span className="badge">Active</span>}</summary>
      <div className="tool-body">
      <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" hidden
        onChange={event => {
          const file = event.target.files?.[0]
          event.target.value = ''
          if (file) onPick(file)
        }}/>
      {problem && <small role="alert">{problem}</small>}
      {!reference && stored.length > 0 && <ul className="reference-recent" aria-label="Recent images">
        {stored.slice(0, RECENT).map(item => <li key={item.id}>
          <button type="button" disabled={busy} onClick={() => onSelect(item)}
            title={`${item.width} × ${item.height}`} aria-label={`Use image ${item.width} by ${item.height}`}>
            <img src={referenceImageUrl(item.id)} alt="" loading="lazy"/>
          </button>
          <button type="button" className="secondary" disabled={busy || item.in_use} onClick={() => void discard(item)}
            title={item.in_use ? 'Used by a queued job' : 'Delete'} aria-label="Delete image"><X size={13}/></button>
        </li>)}
        {stored.length > RECENT && <li><small>+{stored.length - RECENT} older</small></li>}
      </ul>}
      {!reference
        ? <button type="button" className="secondary" disabled={busy} onClick={() => input.current?.click()}>
            <ImagePlus size={15}/> Choose an image
          </button>
        : <>
            <div className="reference-preview">
              <img src={referenceImageUrl(reference.id)} alt="Reference image"/>
              <button type="button" className="secondary" disabled={busy} onClick={onClear}
                aria-label="Deselect reference image" title="Deselect"><X size={15}/></button>
            </div>
            <small>{reference.width} × {reference.height} · the result keeps this size</small>
            <Range label="Change strength" value={denoise} min={REFERENCE_DENOISE.min} max={REFERENCE_DENOISE.max}
              step={0.05} format={value => value.toFixed(2)} onChange={setDenoise}/>
            <small>Low keeps the composition and details; high follows the prompt more.</small>
          </>}
      </div>
    </details>
  )
}
