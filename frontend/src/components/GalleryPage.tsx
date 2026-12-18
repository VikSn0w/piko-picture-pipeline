import { useEffect, useState } from 'react'
import { Play, Maximize, Maximize2, Pencil, UserRound, Wand2, Download, ImageOff, CheckSquare, Search, X, RotateCcw, ImagePlus, Star, Trash2 } from 'lucide-react'
import type { CSSProperties } from 'react'
import type { Job } from '../types'
import { formatTime } from '../types'
import { checkpointShort } from '../services/checkpoints'
import { ImageControls } from './ImageControls'
import { TrashView } from './TrashView'
import type { BulkAction } from '../services/galleryBulk'
import { groupBatches, type GalleryEntry } from '../services/galleryBatches'
import { NSFW_TAG, groupCollections, tagLabel, type Collection, type GallerySort, type NsfwMode, type Visibility } from '../services/galleryTags'


const NSFW_MODES: { id: NsfwMode, label: string }[] = [
  { id: 'hide', label: 'Hide explicit' },
  { id: 'blur', label: 'Blur explicit' },
  { id: 'show', label: 'Show explicit' },
]

function GalleryThumbnail({ jobId, image, blurred }: { jobId: string; image: string; blurred: boolean }) {
  const [failed, setFailed] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const src = `/api/generations/${encodeURIComponent(jobId)}/thumbnail?${new URLSearchParams({ image })}`
  return failed
    ? <span className="gallery-thumbnail-missing"><ImageOff size={20} aria-hidden="true"/> Preview unavailable</span>
    : <img src={src} loading="lazy" decoding="async" alt=""
        className={(blurred ? 'nsfw-blur ' : '') + (loaded ? 'is-loaded' : '')}
        onLoad={() => setLoaded(true)} onError={() => setFailed(true)}/>
}

export function GalleryPage({
  items, total, loading, loaded, hasMore, onLoadMore, onReload,
  galleryVisibility, setGalleryVisibility,
  galleryRating, setGalleryRating,
  gallerySort, setGallerySort,
  query, setQuery, activeTags, setActiveTags, collections, nsfwMode, setNsfwMode,
  imageBusy, onUpdate, onBulk, onUpscale, onOpenViewer, onReuseSettings, onUseAsBase, onUseAsCharacter, onEdit
}: {
  items: Job[]
  total: number
  loading: boolean
  loaded: boolean
  hasMore: boolean
  onLoadMore: () => void
  onReload: () => void
  galleryVisibility: Visibility
  setGalleryVisibility: (v: Visibility) => void
  galleryRating: string
  setGalleryRating: (v: string) => void
  gallerySort: GallerySort
  setGallerySort: (v: GallerySort) => void
  query: string
  setQuery: (v: string) => void
  activeTags: string[]
  setActiveTags: (tags: string[]) => void
  collections: Collection[]
  nsfwMode: NsfwMode
  setNsfwMode: (mode: NsfwMode) => void
  imageBusy: boolean
  onUpdate: (job: Job, image: string, patch: Record<string, string | number | boolean>) => void
  onBulk: (action: BulkAction, entries: { job: Job; image: string }[]) => Promise<number>
  onUpscale: (job: Job, image: string, scale: number, detail?: boolean) => void
  onUseAsCharacter: (job: Job, image: string) => void
  onEdit: (job: Job, image: string) => void
  onOpenViewer: (image: string) => void
  onReuseSettings: (job: Job) => void
  onUseAsBase: (job: Job, image: string) => void
}) {
  useEffect(() => {
    if (!loaded) onReload()
  }, [loaded, onReload])

  const [selecting, setSelecting] = useState(false)
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set())
  const keyOf = (job: Job, image: string) => `${job.id}|${image}`

  // Collections combine (AND): People + Lustify 10 = people made with Lustify 10.
  const toggleTag = (tag: string) =>
    setActiveTags(activeTags.includes(tag) ? activeTags.filter(t => t !== tag) : [...activeTags, tag])
  const groups = groupCollections(collections)
  const filtering = activeTags.length > 0 || query.trim() !== ''

  const galleryItems: GalleryEntry[] = items
    .flatMap(job => job.images.map(image => ({
      job, image, meta: job.gallery_meta?.[image]
    })))
    .filter(({ meta }) => {
      if (galleryVisibility === 'visible' && meta?.hidden) return false
      if (galleryVisibility === 'hidden' && !meta?.hidden) return false
      if (galleryRating !== 'all' && (meta?.rating || 0) !== Number(galleryRating)) return false
      return true
    })
  // Order comes from the server (whole jobs, across all pages); here only the single images are refined.

  // Only what is still shown can be acted on: a filter change or a deletion drops it from the selection.
  const chosen = galleryItems.filter(({ job, image }) => picked.has(keyOf(job, image)))
  const toggle = (job: Job, image: string) => setPicked(prev => {
    const next = new Set(prev)
    const key = keyOf(job, image)
    if (!next.delete(key)) next.add(key)
    return next
  })
  const [trashOpen, setTrashOpen] = useState(false)
  const leaveSelection = () => { setSelecting(false); setPicked(new Set()) }

  async function runBulk(action: BulkAction) {
    const entries = chosen.map(({ job, image }) => ({ job, image }))
    if (!entries.length) return
    const done = await onBulk(action, entries)
    setPicked(new Set())
    // A finished action ends the selection: while it stays on, a click selects instead of opening the image.
    if (done === entries.length) leaveSelection()
  }

  const blocks = groupBatches(galleryItems)

  const renderCard = ({ job, image, meta }: GalleryEntry) => {
    const blurred = nsfwMode === 'blur' && !!job.tags?.includes(NSFW_TAG)
    const isPicked = selecting && picked.has(keyOf(job, image))
    const ratio = job.settings.width > 0 && job.settings.height > 0 ? job.settings.width / job.settings.height : 1
    return (
      <article key={image} className={'card' + (isPicked ? ' picked' : '') + (selecting ? ' selecting' : '')}
        style={{ '--ar': ratio.toFixed(4) } as CSSProperties}>
        {selecting && <label className="gallery-pick">
          <input type="checkbox" checked={picked.has(keyOf(job, image))} onChange={() => toggle(job, image)}
            aria-label="Select this image"/>
        </label>}
        {selecting && <button className="gallery-expand" title="Open" aria-label="Open this image"
          onClick={() => onOpenViewer(image)}><Maximize2 size={15}/></button>}
        <button className="gallery-open" onClick={() => selecting ? toggle(job, image) : onOpenViewer(image)}
          aria-label={selecting ? 'Select this image' : blurred ? 'Open explicit artwork' : `Open artwork: ${job.settings.prompt.slice(0, 100)}`}>
          <GalleryThumbnail key={image} jobId={job.id} image={image} blurred={blurred}/>
        </button>

        <div className="card-flags">
          {meta?.hidden && <span className="flag">Hidden</span>}
          {job.kind === 'upscale' && <span className="flag">Upscale {job.scale}×</span>}
          {job.settings.edit && <span className="flag">Edit</span>}
          {job.kind === 'video' && <span className="flag"><Play size={11} fill="currentColor"/>{job.settings.seconds ? `${job.settings.seconds} s` : 'Video'}</span>}
          {(job.kind === 'inpaint' || job.kind === 'img2img') && <span className="flag">{job.kind === 'inpaint' ? (job.settings.detail_boxes ? 'Detail' : 'Inpaint') : 'Img2img'}</span>}
          {!!meta?.rating && <span className="flag rating"><Star size={11} fill="currentColor"/>{meta.rating}</span>}
        </div>

        {!selecting && <div className="card-overlay">
          <ImageControls job={job} image={image} imageBusy={imageBusy} onUpdate={onUpdate} compact/>
          <div className="card-meta">
            <p className={'card-prompt' + (blurred ? ' nsfw-blur' : '')}>{job.settings.prompt}</p>
            <small>
              {checkpointShort(job.settings.model)} · {job.settings.width}×{job.settings.height}
              {typeof job.settings.seed === 'number' && job.kind !== 'upscale' && ` · seed ${job.settings.seed}`}
              {job.duration_seconds != null && ` · ${formatTime(job.duration_seconds)}`}
            </small>
            <div className="card-actions">
              {job.kind === 'video' ? null : <>
              {job.kind !== 'upscale' && !job.settings.edit && (
                <button className="icon" title="Reuse settings" aria-label="Reuse settings" onClick={() => onReuseSettings(job)}>
                  <RotateCcw size={15}/>
                </button>
              )}
              <button className="icon" title="Use as base image" aria-label="Use as base image" disabled={imageBusy} onClick={() => onUseAsBase(job, image)}>
                <ImagePlus size={15}/>
              </button>
              <button className="icon" title="Edit this photo with an instruction" aria-label="Edit this photo" disabled={imageBusy}
                onClick={() => onEdit(job, image)}>
                <Pencil size={15}/>
              </button>
              <button className="icon" title="Use as character (Klein)" aria-label="Use as character" disabled={imageBusy}
                onClick={() => onUseAsCharacter(job, image)}>
                <UserRound size={15}/>
              </button>
              {job.kind !== 'upscale' && [2, 4].map(scale => (
                <button key={scale} className="icon" title={`Upscale ${scale}×`} aria-label={`Upscale ${scale}×`} disabled={imageBusy}
                  onClick={() => onUpscale(job, image, scale)}>
                  <Maximize size={14}/><span className="num">{scale}</span>
                </button>
              ))}
              {job.kind !== 'upscale' && (
                <button className="icon" title="Upscale 2× and add detail" aria-label="Upscale 2× and add detail" disabled={imageBusy}
                  onClick={() => onUpscale(job, image, 2, true)}>
                  <Wand2 size={14}/><span className="num">2+</span>
                </button>
              )}
              </>}
              <a className="secondary icon" href={image} download title="Download" aria-label="Download"><Download size={15}/></a>
            </div>
          </div>
        </div>}
      </article>
    )
  }

  return (
    <div className="gallery-layout">
      <aside className="collections" aria-label="Collections">
        <button className={`collection-item${activeTags.length || trashOpen ? '' : ' active'}`} aria-pressed={!activeTags.length && !trashOpen}
          onClick={() => { setActiveTags([]); setTrashOpen(false) }}>
          <span>All images</span>
        </button>
        <button className={`collection-item trash-toggle${trashOpen ? ' active' : ''}`} aria-pressed={trashOpen}
          onClick={() => setTrashOpen(open => !open)}>
          <span><Trash2 size={14} aria-hidden="true"/> Trash</span>
        </button>
        {groups.map(group => (
          <section key={group.title} className="collection-group" aria-label={group.title}>
            <h3>{group.title}</h3>
            {group.items.map(item => (
              <button key={item.tag} className={`collection-item${activeTags.includes(item.tag) ? ' active' : ''}`}
                aria-pressed={activeTags.includes(item.tag)} onClick={() => toggleTag(item.tag)}>
                <span>{item.label}</span><small className="num">{item.images}</small>
              </button>
            ))}
          </section>
        ))}
        {!groups.length && <p className="collection-empty">Collections appear here as you generate.</p>}
      </aside>

      {trashOpen ? <TrashView onRestored={onReload}/> : <div className="gallery-main">
        <div className="gallery-toolbar">
          <div className="gallery-search">
            <Search size={16} aria-hidden="true"/>
            <input type="search" value={query} onChange={e => setQuery(e.target.value)}
              placeholder="Search prompts, models, notes, tags…" aria-label="Search the gallery"/>
            {query && <button className="icon ghost" aria-label="Clear search" onClick={() => setQuery('')}><X size={15}/></button>}
          </div>
          <select aria-label="Explicit content" value={nsfwMode} onChange={e => setNsfwMode(e.target.value as NsfwMode)}>
            {NSFW_MODES.map(m => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
          <select aria-label="Visibility" value={galleryVisibility} onChange={e => setGalleryVisibility(e.target.value as Visibility)}>
            <option value="visible">Visible</option>
            <option value="hidden">Hidden</option>
            <option value="all">All images</option>
          </select>
          <select aria-label="Rating" value={galleryRating} onChange={e => setGalleryRating(e.target.value)}>
            <option value="all">All ratings</option>
            <option value="0">Unrated</option>
            {[5, 4, 3, 2, 1].map(n => <option key={n} value={n}>{n} {n === 1 ? 'star' : 'stars'}</option>)}
          </select>
          <select aria-label="Sort by" value={gallerySort} onChange={e => setGallerySort(e.target.value as GallerySort)}>
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="rating">Highest rating</option>
            <option value="duration">Fastest generation</option>
          </select>
        </div>

        <div className="gallery-bar">
          <p className="gallery-count">
            <b className="num">{galleryItems.length}</b> image{galleryItems.length === 1 ? '' : 's'}
            {nsfwMode === 'hide' && !activeTags.includes(NSFW_TAG) && ' · explicit hidden'}
            <small> · {items.length} of {total} jobs loaded</small>
          </p>
          {activeTags.map(tag => (
            <button key={tag} className="filter-chip" onClick={() => toggleTag(tag)} aria-label={`Remove filter ${tagLabel(tag)}`}>
              {tagLabel(tag)} <X size={12}/>
            </button>
          ))}
          {filtering && (
            <button className="ghost" onClick={() => { setActiveTags([]); setQuery('') }}>Clear filters</button>
          )}
          <span className="gallery-bar-spacer"/>
          {!selecting
            ? <button onClick={() => setSelecting(true)}><CheckSquare size={15}/> Select</button>
            : <div className="gallery-bulk" aria-label="Select images">
                <strong className="num">{chosen.length} selected</strong>
                <button disabled={imageBusy || !galleryItems.length}
                  onClick={() => setPicked(new Set(galleryItems.map(({ job, image }) => keyOf(job, image))))}>
                  Select all shown ({galleryItems.length})
                </button>
                <button disabled={!chosen.length} onClick={() => setPicked(new Set())}>Clear</button>
                <button disabled={imageBusy || !chosen.length} onClick={() => void runBulk('hide')}>Hide</button>
                <button disabled={imageBusy || !chosen.length} onClick={() => void runBulk('show')}>Show</button>
                <button className="delete-image" disabled={imageBusy || !chosen.length} onClick={() => void runBulk('delete')}>Delete</button>
                <button className="primary" onClick={leaveSelection}>Done</button>
              </div>}
        </div>

        <div className="gallery">
          {blocks.map(block => block.entries.length > 1 ? (
            <section key={block.key} className="gallery-batch" aria-label={`${block.entries.length} images from one prompt`}>
              <header className="gallery-batch-head">
                <p className={'gallery-batch-prompt' + (nsfwMode === 'blur' && !!block.entries[0].job.tags?.includes(NSFW_TAG) ? ' nsfw-blur' : '')}>
                  {block.entries[0].job.settings.prompt}
                </p>
                <small>{block.entries.length} images · {block.seeds}</small>
              </header>
              <div className="gallery-batch-row">{block.entries.map(renderCard)}</div>
            </section>
          ) : renderCard(block.entries[0]))}
        </div>

        {!galleryItems.length && loaded && (
          <p className="empty-state">No images match these filters.</p>
        )}

        {hasMore && (
          <div className="gallery-load-more">
            <button disabled={loading} onClick={onLoadMore}>
              {loading ? 'Loading…' : 'Load more'}
            </button>
          </div>
        )}
      </div>}
    </div>
  )
}
