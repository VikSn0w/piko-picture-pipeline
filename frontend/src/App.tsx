import { useEffect, useMemo, useRef, useState } from 'react'
import './App.css'
import { api } from './services/api'
import { apiErrorMessage } from './services/revisions'
import { REFERENCE_DENOISE, uploadReference, type Reference } from './services/references'
import { useLiveQueue } from './hooks/useLiveQueue'
import { useGalleryHistory } from './hooks/useGalleryHistory'
import { useGalleryCollections } from './hooks/useGalleryCollections'
import { useDebounced } from './hooks/useDebounced'
import { TopBar, nav } from './components/TopBar'
import { ProgressPanel } from './components/ProgressPanel'
import { CreatePage } from './components/CreatePage'
import { GalleryPage } from './components/GalleryPage'
import { QueuePage } from './components/QueuePage'
import { UpscalePage } from './components/UpscalePage'
import { PersonasPage } from './components/PersonasPage'
import { EditPage } from './components/EditPage'
import { useDelayedFlag } from './hooks/useDelayedFlag'
import { useAutoFix } from './services/autofix'
import type { ImportJob } from './services/importJobs'
import { ImageViewer } from './components/ImageViewer'
import { bulkList, type BulkAction } from './services/galleryBulk'
import { loadSeedMode, randomSeed, saveSeedMode, type SeedMode } from './services/seedMode'
import {
  buildFilters, loadNsfwMode, loadView, saveNsfwMode, saveView, type GallerySort, type NsfwMode, type Visibility
} from './services/galleryTags'
import type { Job, Settings } from './types'
import { defaultSettings } from './types'
import { checkpointParams, checkpointShort, reusableSettings } from './services/checkpoints'

export default function App() {
  const [settings, setSettings] = useState<Settings>(defaultSettings)
  const { gpu, jobs, batchProgress, connected } = useLiveQueue()
  const autofix = useAutoFix()
  const gpuDown = useDelayedFlag(connected && !gpu.online, 8000)
  const [galleryQuery, setGalleryQuery] = useState('')
  const [galleryTags, setGalleryTags] = useState<string[]>([])
  const [nsfwMode, setNsfwMode] = useState<NsfwMode>(loadNsfwMode)
  const debouncedQuery = useDebounced(galleryQuery, 300)
  const [galleryVisibility, setGalleryVisibility] = useState<Visibility>(() => loadView().visibility)
  const [galleryRating, setGalleryRating] = useState(() => loadView().rating)
  const [gallerySort, setGallerySort] = useState<GallerySort>(() => loadView().sort)
  useEffect(() => {
    saveView({ visibility: galleryVisibility, rating: galleryRating, sort: gallerySort })
  }, [galleryVisibility, galleryRating, gallerySort])
  const galleryFilters = useMemo(
    () => buildFilters(debouncedQuery, galleryTags, nsfwMode,
      { visibility: galleryVisibility, rating: galleryRating, sort: gallerySort }),
    [debouncedQuery, galleryTags, nsfwMode, galleryVisibility, galleryRating, gallerySort])
  const gallery = useGalleryHistory(galleryFilters)
  const [collectionsVersion, setCollectionsVersion] = useState(0)

  const currentJob = jobs.find(j => j.state === 'running')
    || jobs.find(j => j.state === 'queued')
    || jobs.find(j => j.state === 'dispatching')

  const [page, setPage] = useState('create')
  const [editPhoto, setEditPhoto] = useState<Reference | null>(null)
  const [selected, setSelected] = useState<string | null>(null)

  const viewerRef = useRef<HTMLDialogElement>(null)
  const [viewerImage, setViewerImage] = useState<string | null>(null)
  // Job of an image opened from the revision strip, which may not be in the loaded gallery pages.
  const [viewerFallbackJob, setViewerFallbackJob] = useState<Job | null>(null)
  const [zoomed, setZoomed] = useState(false)

  function openViewer(image: string, job?: Job) {
    setViewerImage(image)
    setViewerFallbackJob(job ?? null)
    setZoomed(false)
    if (!viewerRef.current?.open) viewerRef.current?.showModal()
  }

  const [busy, setBusy] = useState(false)
  const [queueMode, setQueueMode] = useState(false)
  const [seedMode, setSeedModeState] = useState<SeedMode>(loadSeedMode)
  const setSeedMode = (mode: SeedMode) => { setSeedModeState(mode); saveSeedMode(mode) }

  const prompts = settings.prompt
    .split(/\r?\n/)
    .map(p => p.trim())
    .filter(Boolean)

  const [error, setError] = useState('')
  const [reference, setReference] = useState<Reference | null>(null)
  const [denoise, setDenoise] = useState(REFERENCE_DENOISE.default)
  const [imageBusy, setImageBusy] = useState(false)
  const [notice, setNotice] = useState('')

  const { loaded: galleryLoaded, mergeLive } = gallery
  useEffect(() => {
    if (galleryLoaded) mergeLive(jobs)
  }, [jobs, galleryLoaded, mergeLive])

  const completedCount = jobs.filter(j => j.state === 'completed').length
  // A new finished job can add or grow a collection, so its count is part of the reload key.
  const collections = useGalleryCollections(page === 'gallery', collectionsVersion + completedCount)

  const liveCompleted = jobs.filter(j => j.state === 'completed')
  const active = jobs.filter(j =>
    ['waiting', 'dispatching', 'queued', 'running'].includes(j.state)
  )

  // The big Create-page canvas only needs the most recently finished
  // image for instant feedback -- the live WS feed is enough for that,
  // it does not need the full paginated history.
  const visibleImages = liveCompleted.flatMap(job =>
    job.images.filter(image => !job.gallery_meta?.[image]?.hidden)
  )

  const preview =
    selected && visibleImages.includes(selected) ? selected : visibleImages[0]

  // The viewer can be opened from the Create preview (live feed) or from
  // the Gallery (paginated history) -- search both.
  const viewerJob = [...jobs, ...gallery.items].find(
    job => viewerImage && job.images.includes(viewerImage)
  ) ?? (viewerImage && viewerFallbackJob?.images.includes(viewerImage) ? viewerFallbackJob : undefined)

  /** Takes the settings of an old job into Create; a removed checkpoint is replaced by the default one. */
  function adoptSettings(next: Settings, notice?: string) {
    const { settings: usable, from } = reusableSettings(next.persona && next.scene ? { ...next, prompt: next.scene } : next)
    setSettings(usable)
    if (from) setNotice(`${from} was removed: switched to ${checkpointShort(usable.model)} with its recommended parameters.`)
    else if (notice) setNotice(notice)
  }

  function change<K extends keyof Settings>(key: K, value: Settings[K]) {
    setSettings(s => ({ ...s, [key]: value }))
  }

  async function adoptReference(blob: Blob) {
    setBusy(true)
    setError('')
    try {
      const next = await uploadReference(blob)
      setReference(next)
      setQueueMode(false)
    } catch (e) {
      setError(apiErrorMessage(e, 'Could not use this image as a reference.'))
    } finally {
      setBusy(false)
    }
  }

  // Deselects only: the image stays in "Recent images" until the user deletes it there.
  const clearReference = () => setReference(null)

  async function useAsBase(job: Job, image: string) {
    setImageBusy(true)
    try {
      const response = await fetch(image)
      if (!response.ok) throw new Error('Could not load the original image.')
      await adoptReference(await response.blob())
      adoptSettings({ ...job.settings, seed: null })
      setPage('create')
    } catch (e) {
      setError(apiErrorMessage(e, e instanceof Error ? e.message : 'Could not use this image as a base.'))
    } finally {
      setImageBusy(false)
    }
  }

  /** Opens this image in the Edit page: stores it as a private photo and hands it over. */
  async function useForEdit(_job: Job, image: string) {
    setImageBusy(true)
    setError('')
    try {
      const response = await fetch(image)
      if (!response.ok) throw new Error('Could not load the image.')
      setEditPhoto(await uploadReference(await response.blob()))
      setPage('edit')
    } catch (e) {
      setError(apiErrorMessage(e, e instanceof Error ? e.message : 'Could not open this image for editing.'))
    } finally {
      setImageBusy(false)
    }
  }

  /** Keeps the person of this image: stores it as a reference, switches to Klein and points Character at it. */
  async function useAsCharacter(_job: Job, image: string) {
    setImageBusy(true)
    setError('')
    try {
      const response = await fetch(image)
      if (!response.ok) throw new Error('Could not load the image.')
      const stored = await uploadReference(await response.blob())
      setReference(null)
      setQueueMode(false)
      setSettings(s => ({
        ...s, model: 'klein', ...checkpointParams('klein'), character: stored.id, loras: [], hires: null,
        prompt: s.prompt.trim() ? s.prompt : 'The same woman ',
      }))
      setPage('create')
      setNotice('Character set. Start the prompt with "The same woman…" and describe the new scene.')
    } catch (e) {
      setError(apiErrorMessage(e, e instanceof Error ? e.message : 'Could not use this image as a character.'))
    } finally {
      setImageBusy(false)
    }
  }

  /** Jobs read from a JSON text (Import panel): one batch, each job with its own settings. */
  async function importJobs(jobs: ImportJob[]) {
    setError('')
    try {
      await api('generate/batch', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jobs: jobs.map(job => ({ ...job, ...(autofix.active ? { autofix: true } : {}) })) }),
      })
      setNotice(`${jobs.length} jobs queued from the import`)
    } catch (e) {
      setError(apiErrorMessage(e, 'Could not queue the import.'))
      throw e
    }
  }

  /** The same prompt and seed on several checkpoints, each with its own recommended parameters: one job per model. */
  async function compareModels(models: string[]) {
    setBusy(true)
    setError('')
    try {
      const seed = settings.seed ?? randomSeed()
      const jobs = models.map(model => ({
        ...settings, ...checkpointParams(model), model, seed, batch: 1, loras: [], hires: null, character: null, clip_skip: null,
        ...(autofix.active ? { autofix: true } : {}),
      }))
      await api('generate/batch', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ jobs }),
      })
      setNotice(`Comparing ${models.length} models on the same seed: the images will appear together in the Gallery`)
    } catch (e) {
      setError(apiErrorMessage(e, 'Could not queue the comparison.'))
    } finally {
      setBusy(false)
    }
  }

  async function generate() {
    setBusy(true)
    setError('')

    try {
      if (reference && !queueMode) {
        await api('generate/from-reference', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            reference_id: reference.id, denoise,
            model: settings.model, prompt: settings.prompt, negative: settings.negative,
            steps: settings.steps, cfg: settings.cfg, seed: settings.seed,
            sampler: settings.sampler, scheduler: settings.scheduler,
            clip_skip: settings.clip_skip ?? null, loras: settings.loras ?? [],
          }),
        })
        setSelected(null)
        return
      }

      // "Different seeds": several images are queued as separate jobs, one seed each (random ones are drawn by the
      // server, a fixed seed counts up: seed, seed+1, …), so every image can be reproduced on its own. Jobs queued
      // together share a batch_id, which is what the Gallery groups by.
      // "Same seed": one seed for everything, so the batch stays one job per prompt (its images differ by position
      // in the batch) and a queue of prompts can be compared on equal terms.
      const shared = seedMode === 'same' ? settings.seed ?? randomSeed() : null
      const extra = autofix.active ? { autofix: true } : {}
      const jobs = (queueMode ? prompts : [settings.prompt]).flatMap(prompt =>
        shared !== null
          ? [{ ...settings, ...extra, prompt, seed: shared }]
          : Array.from({ length: settings.batch }, (_, i) => ({
            ...settings, ...extra, prompt, batch: 1,
            seed: settings.seed === null ? null : (settings.seed + i) % 2147483648,
          })))
      const split = jobs.length > 1
      const endpoint = split ? 'generate/batch' : 'generate'
      const body = split ? { jobs } : jobs[0]

      await api(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      })

      setSelected(null)
    } catch (e) {
      setError(apiErrorMessage(e, 'Could not queue the generation.'))
    } finally {
      setBusy(false)
    }
  }

  function applyLocalGalleryPatch(
    job: Job, image: string, patch: Record<string, string | number | boolean>
  ) {
    if (patch.delete) {
      const images = job.images.filter(i => i !== image)
      gallery.patchItem(job.id, { images })
      return
    }

    const meta = job.gallery_meta?.[image] || { rating: 0, note: '', hidden: false, deleted: false }
    const nextMeta = {
      ...meta,
      ...(typeof patch.rating === 'number' ? { rating: patch.rating } : {}),
      ...(typeof patch.note === 'string' ? { note: patch.note } : {}),
      ...(typeof patch.hidden === 'boolean' ? { hidden: patch.hidden } : {})
    }

    gallery.patchItem(job.id, {
      gallery_meta: { ...job.gallery_meta, [image]: nextMeta }
    })
  }

  const BULK_CHUNK = 100

  async function bulkUpdate(action: BulkAction, entries: { job: Job; image: string }[]) {
    setImageBusy(true)
    setError('')
    let done = 0
    const failures: string[] = []
    try {
      for (let start = 0; start < entries.length; start += BULK_CHUNK) {
        const chunk = entries.slice(start, start + BULK_CHUNK)
        const result: unknown = await api('gallery/bulk', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action, items: chunk.map(({ job, image }) => ({ job_id: job.id, image })) }),
        })
        const doneList = bulkList(result, 'done')
        gallery.applyBulk(action, doneList)
        done += doneList.length
        failures.push(...bulkList(result, 'failed').map(item => String(item.error ?? 'failed')))
        if (action === 'delete') {
          for (const item of doneList) {
            if (viewerImage === item.image) viewerRef.current?.close()
            if (selected === item.image) setSelected(null)
          }
        }
      }
      const verb = action === 'delete' ? 'moved to the Trash (restorable for 7 days)' : action === 'hide' ? 'hidden' : 'restored'
      setNotice(`${done} image${done === 1 ? '' : 's'} ${verb}` + (failures.length ? ` · ${failures.length} failed (${[...new Set(failures)].join(', ')})` : ''))
    } catch (e) {
      setError(apiErrorMessage(e, 'Could not update the selected images.'))
    } finally {
      setImageBusy(false)
      setCollectionsVersion(v => v + 1)
    }
    return done
  }

  async function updateImage(
    job: Job, image: string, patch: Record<string, string | number | boolean>
  ) {
    setImageBusy(true)
    setError('')

    try {
      await api(`generations/${job.id}/gallery`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image, ...patch })
      })

      // The live WS feed refreshes itself every tick; the paginated
      // gallery history does not, so patch it locally for instant feedback.
      if (gallery.items.some(j => j.id === job.id)) {
        applyLocalGalleryPatch(job, image, patch)
      }

      if (patch.delete) {
        setNotice('Moved to the Trash: restorable for 7 days from Gallery → Trash')
        if (viewerImage === image) viewerRef.current?.close()
        if (selected === image) setSelected(null)
      }

      if (typeof patch.hidden === 'boolean') {
        setNotice(patch.hidden ? 'Image hidden' : 'Image restored')
      }
    } catch (e) {
      setError(String(e))
    } finally {
      setImageBusy(false)
    }
  }

  async function upscaleImage(job: Job, image: string, scale: number, detail = false) {
    setImageBusy(true)
    setError('')
    setNotice('')

    try {
      await api(`generations/${job.id}/upscale`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image, scale, ...(detail ? { refine: true } : {}) })
      })

      setNotice(`Upscale ${scale}x${detail ? ' with detail' : ''} added to queue`)
    } catch (e) {
      setError(String(e))
    } finally {
      setImageBusy(false)
    }
  }

  return (
    <div className={'studio studio-' + page}>
      <TopBar page={page} setPage={setPage} activeCount={active.length} gpu={gpu} connected={connected} />

      <ProgressPanel currentJob={currentJob} batchProgress={batchProgress} />

      <main className={'page page-' + page}>
        <h1 className="sr-only">{nav.find(item => item.id === page)?.title ?? 'Piko Picture Pipeline'}</h1>
        {gpuDown && <p className="studio-banner" role="status">The GPU machine is unreachable. Jobs wait in the queue and start by themselves when it is back.</p>}
        {notice && <p className="studio-notice">{notice}</p>}
        {page !== 'create' && error && <p className="error">{error}</p>}

        {page === 'create' && (
          <CreatePage
            settings={settings} change={change} setSettings={setSettings}
            preview={preview} busy={busy} queueMode={queueMode} setQueueMode={setQueueMode}
            seedMode={seedMode} setSeedMode={setSeedMode}
            prompts={prompts} error={error} generate={generate}
            reference={reference} denoise={denoise} setDenoise={setDenoise}
            onPickReference={file => void adoptReference(file)} onClearReference={clearReference}
            onSelectReference={next => { setReference(next); setQueueMode(false) }} onCompare={models => void compareModels(models)} onImport={importJobs}
            onManagePersonas={() => setPage('personas')}
          />
        )}

        {page === 'gallery' && (
          <GalleryPage
            items={gallery.items} total={gallery.total} loading={gallery.loading}
            loaded={gallery.loaded} hasMore={gallery.hasMore}
            onLoadMore={gallery.loadMore} onReload={gallery.reload}
            galleryVisibility={galleryVisibility} setGalleryVisibility={setGalleryVisibility}
            galleryRating={galleryRating} setGalleryRating={setGalleryRating}
            query={galleryQuery} setQuery={setGalleryQuery}
            activeTags={galleryTags} setActiveTags={setGalleryTags} collections={collections}
            nsfwMode={nsfwMode} setNsfwMode={mode => { setNsfwMode(mode); saveNsfwMode(mode) }}
            gallerySort={gallerySort} setGallerySort={setGallerySort}
            imageBusy={imageBusy} onUpdate={updateImage} onUpscale={upscaleImage}
            onOpenViewer={openViewer} onUseAsBase={useAsBase} onUseAsCharacter={useAsCharacter} onEdit={useForEdit}
            onBulk={bulkUpdate}
            onReuseSettings={job => {
              adoptSettings(job.settings)
              setPage('create')
            }}
          />
        )}

        {page === 'personas' && (
          <PersonasPage jobs={jobs} onOpenViewer={openViewer} onNotice={setNotice}
            onUse={persona => { change('persona', persona.id); setPage('create') }}/>
        )}

        {page === 'edit' && <EditPage jobs={jobs} photo={editPhoto} onPhoto={setEditPhoto} onOpenViewer={openViewer} onNotice={setNotice} />}

        {page === 'upscale' && <UpscalePage jobs={jobs} onOpenViewer={openViewer} onNotice={setNotice} />}

        {page === 'queue' && <QueuePage jobs={jobs} />}
      </main>

      <ImageViewer
        viewerRef={viewerRef} viewerImage={viewerImage} viewerJob={viewerJob}
        zoomed={zoomed} setZoomed={setZoomed} imageBusy={imageBusy}
        onUpdate={updateImage}
        onOpen={openViewer}
        onNotice={message => { setError(''); setNotice(message) }}
        onUsePrompt={(job, positive, negative) => {
          adoptSettings({ ...job.settings, prompt: positive, negative, seed: null })
          setViewerImage(null); setViewerFallbackJob(null); setZoomed(false)
          viewerRef.current?.close()
          setPage('create')
          setNotice(n => n.includes('was removed') ? n : 'Prompt fixes applied. Review them, then generate.')
        }}
        onClose={() => { setViewerImage(null); setViewerFallbackJob(null); setZoomed(false) }}
      />
    </div>
  )
}
