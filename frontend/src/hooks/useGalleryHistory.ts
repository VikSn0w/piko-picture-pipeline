import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../services/api'
import type { Job } from '../types'
import type { BulkAction } from '../services/galleryBulk'
import { filtersKey, historyQuery, jobMatches, type GalleryFilters } from '../services/galleryTags'

const PAGE_SIZE = 60

/** Paginated job history for the Gallery page (GET /api/generations/history).
 * Deliberately separate from the WebSocket live feed, which only carries
 * active jobs + a small recent window — see ARCHITECTURE.md. */
export function useGalleryHistory(filters: GalleryFilters) {
  const [items, setItems] = useState<Job[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const filtersRef = useRef(filters)
  const requestId = useRef(0)
  const key = filtersKey(filters)

  useEffect(() => { filtersRef.current = filters })

  const fetchPage = useCallback(async (offset: number, replace: boolean) => {
    const id = ++requestId.current  // a slower, older answer must not overwrite a newer one
    setLoading(true)

    try {
      const page = await api(`generations/history?${historyQuery(filtersRef.current, PAGE_SIZE, offset)}`)
      if (id !== requestId.current) return
      setItems(prev => replace ? page.items : [...prev, ...page.items])
      setTotal(page.total)
      setLoaded(true)
    } finally {
      if (id === requestId.current) setLoading(false)
    }
  }, [])

  // Changing a filter reloads the list from the start, once the Gallery has been opened at least once.
  useEffect(() => {
    if (loaded) void fetchPage(0, true)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  const reload = useCallback(() => fetchPage(0, true), [fetchPage])

  const loadMore = useCallback(() => {
    if (!loading) fetchPage(items.length, false)
  }, [fetchPage, items.length, loading])

  /** Refresh a single job in-place (e.g. after rating/hide/delete) without
   * re-fetching the whole loaded range. */
  const patchItem = useCallback((jobId: string, patch: Partial<Job>) => {
    setItems(prev => prev.map(j => j.id === jobId ? { ...j, ...patch } : j))
  }, [])

  const removeItem = useCallback((jobId: string) => {
    setItems(prev => prev.filter(j => j.id !== jobId))
    setTotal(t => Math.max(0, t - 1))
  }, [])

  /** Adds jobs the live feed reports as finished and the loaded history does not have yet, so a new
   * generation shows up in the Gallery without a page refresh. Jobs already loaded are left alone
   * (their local edits, e.g. a hide, must not be overwritten by an older snapshot). */
  const mergeLive = useCallback((live: Job[]) => {
    setItems(prev => {
      const known = new Set(prev.map(j => j.id))
      const fresh = live.filter(j => j.state === 'completed' && j.images.length > 0 && !known.has(j.id)
        && jobMatches(j, filtersRef.current))
      if (!fresh.length) return prev
      setTotal(t => t + fresh.length)
      return [...fresh, ...prev].sort((a, b) => b.created - a.created)
    })
  }, [])

  /** Applies a finished bulk action to the loaded jobs (one pass, so several images of one job work). */
  const applyBulk = useCallback((action: BulkAction, done: { job_id: string; image: string }[]) => {
    if (!done.length) return
    setItems(prev => prev.map(job => {
      const mine = new Set(done.filter(d => d.job_id === job.id).map(d => d.image))
      if (!mine.size) return job
      if (action === 'delete') return { ...job, images: job.images.filter(image => !mine.has(image)) }
      const meta = { ...job.gallery_meta }
      for (const image of mine) {
        const current = meta[image] ?? { rating: 0, note: '', hidden: false, deleted: false }
        meta[image] = { ...current, hidden: action === 'hide' }
      }
      return { ...job, gallery_meta: meta }
    }))
  }, [])

  return {
    items, total, loading, loaded,
    hasMore: items.length < total,
    reload, loadMore, patchItem, removeItem, mergeLive, applyBulk
  }
}
