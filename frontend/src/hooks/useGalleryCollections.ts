import { useEffect, useState } from 'react'
import { api } from '../services/api'
import { parseCollections, type Collection } from '../services/galleryTags'

/** The automatic collections (GET /api/gallery/collections). Reloads when `version` changes; a failed
 * request keeps the last list, the Gallery still works without the sidebar. */
export function useGalleryCollections(enabled: boolean, version: number) {
  const [collections, setCollections] = useState<Collection[]>([])
  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    api('gallery/collections')
      .then((payload: unknown) => { if (!cancelled) setCollections(parseCollections(payload)) })
      .catch(() => undefined)
    return () => { cancelled = true }
  }, [enabled, version])
  return collections
}
