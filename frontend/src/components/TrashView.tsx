import { useCallback, useEffect, useState } from 'react'
import { RotateCcw, Trash2 } from 'lucide-react'
import { deleteForever, fetchTrash, restoreFromTrash, trashImageUrl, type TrashItem } from '../services/trash'
import { apiErrorMessage } from '../services/revisions'

/** Deleted images, restorable until their time is up. Deleting forever asks inline, never with a dialog. */
export function TrashView({ onRestored }: { onRestored: () => void }) {
  const [items, setItems] = useState<TrashItem[] | null>(null)
  const [days, setDays] = useState(7)
  const [error, setError] = useState('')
  const [confirming, setConfirming] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback((signal: AbortSignal) => {
    fetchTrash(signal)
      .then(result => { if (!signal.aborted) { setItems(result.items); setDays(result.retentionDays) } })
      .catch(reason => { if (!signal.aborted) setError(apiErrorMessage(reason, 'Could not load the trash.')) })
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
    return () => controller.abort()
  }, [load])

  const key = (item: TrashItem) => `${item.job_id}:${item.image}`

  async function act(item: TrashItem, action: 'restore' | 'forever') {
    setBusy(true)
    setError('')
    try {
      await (action === 'restore' ? restoreFromTrash(item) : deleteForever(item))
      setItems(current => (current ?? []).filter(other => key(other) !== key(item)))
      setConfirming(null)
      if (action === 'restore') onRestored()
    } catch (reason) {
      setError(apiErrorMessage(reason, action === 'restore' ? 'Could not restore this image.' : 'Could not delete this image.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="gallery-main trash-view">
      <p className="gallery-count">
        <b>Trash</b> · deleted images stay here for {days} days, then are removed for good.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
      {items && !items.length && <p className="empty-state">The trash is empty.</p>}
      <div className="trash-grid">
        {(items ?? []).map(item => (
          <article key={key(item)} className="trash-card">
            <img src={trashImageUrl(item)} alt="" loading="lazy" decoding="async"/>
            <p className="trash-prompt" title={item.prompt}>{item.prompt}</p>
            <div className="trash-actions">
              <small className="num">{item.days_left < 1 ? 'Last day' : `${Math.ceil(item.days_left)} d left`}</small>
              <button type="button" disabled={busy} onClick={() => void act(item, 'restore')}><RotateCcw size={14}/> Restore</button>
              {confirming === key(item)
                ? <button type="button" className="delete-image" disabled={busy} onClick={() => void act(item, 'forever')}>Delete forever</button>
                : <button type="button" className="icon ghost" aria-label="Delete forever" disabled={busy}
                    onClick={() => setConfirming(key(item))}><Trash2 size={14}/></button>}
            </div>
          </article>
        ))}
      </div>
    </div>
  )
}
