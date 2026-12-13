import { useState, type ReactNode } from 'react'
import { X } from 'lucide-react'

const key = (id: string) => `piko.note.${id}`

/** A quiet one-line reminder. It never blocks anything, and once dismissed it stays away on this device. */
export function DismissibleNote({ id, children }: { id: string; children: ReactNode }) {
  const [hidden, setHidden] = useState(() => {
    try { return localStorage.getItem(key(id)) === '1' } catch { return false }
  })
  if (hidden) return null
  return (
    <p className="soft-note" role="note">
      <span>{children}</span>
      <button type="button" className="icon ghost" aria-label="Dismiss this note" onClick={() => {
        try { localStorage.setItem(key(id), '1') } catch { /* private mode: it just comes back next time */ }
        setHidden(true)
      }}><X size={13}/></button>
    </p>
  )
}
