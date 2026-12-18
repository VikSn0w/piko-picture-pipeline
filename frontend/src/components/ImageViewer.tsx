import { useState } from 'react'
import { Clapperboard, Columns2, Download, WandSparkles, X } from 'lucide-react'
import type { Job } from '../types'
import { ImageControls } from './ImageControls'
import { EvaluationPanel } from './EvaluationPanel'
import { RevisePanel } from './RevisePanel'
import { AnimatePanel } from './AnimatePanel'
import { VideoInfo } from './VideoInfo'
import { ImageInfo } from './ImageInfo'
import { isVideoFile, useVideoAvailable } from '../services/video'
import { CompareSlider } from './CompareSlider'
import { RevisionStrip } from './RevisionStrip'
import { isRevision } from '../services/revisions'
import { referenceIdOf, referenceImageUrl } from '../services/references'
import { checkpointShort } from '../services/checkpoints'

type Mode = 'view' | 'revise' | 'compare' | 'animate'

export function ImageViewer({
  viewerRef, viewerImage, viewerJob, zoomed, setZoomed,
  imageBusy, onUpdate, onClose, onOpen, onNotice, onUsePrompt
}: {
  viewerRef: React.RefObject<HTMLDialogElement | null>
  viewerImage: string | null
  viewerJob?: Job
  zoomed: boolean
  setZoomed: (v: boolean) => void
  imageBusy: boolean
  onUpdate: (job: Job, image: string, patch: Record<string, string | number | boolean>) => void
  onClose: () => void
  onOpen: (image: string, job: Job) => void
  onNotice: (message: string) => void
  onUsePrompt: (job: Job, positive: string, negative: string) => void
}) {
  // The mode belongs to the image it was chosen for: opening another image resets it to 'view'.
  const [chosen, setChosen] = useState<{ image: string | null; mode: Mode }>({ image: null, mode: 'view' })
  const mode: Mode = chosen.image === viewerImage ? chosen.mode : 'view'
  const setMode = (next: Mode) => setChosen({ image: viewerImage, mode: next })

  const isVideo = isVideoFile(viewerImage)
  const videoAvailable = useVideoAvailable()
  const canRevise = viewerJob?.state === 'completed' && !!viewerImage && !isVideo
  const referenceId = referenceIdOf(viewerJob?.source_image)
  // A revision of another generation's output can be compared with that output's evaluation.
  const baseline = viewerJob && isRevision(viewerJob) && viewerJob.parent_job_id && viewerJob.source_image && !referenceId
    ? { jobId: viewerJob.parent_job_id, image: `/images/${viewerJob.source_image}` } : undefined
  // An edit (Edit page) is compared with the photo that was changed; a revision with the image it was made from.
  const before = viewerJob && isRevision(viewerJob) && viewerJob.source_image
    ? (referenceId ? referenceImageUrl(referenceId) : `/images/${viewerJob.source_image}`)
    : viewerJob?.settings.edit && viewerJob.settings.character ? referenceImageUrl(viewerJob.settings.character) : null

  return (
    <dialog
      ref={viewerRef}
      className="image-viewer"
      aria-label="Image viewer"
      onClose={onClose}
      onClick={e => {
        if (e.target === e.currentTarget) e.currentTarget.close()
      }}>

      <div className="viewer-toolbar">
        <strong className="viewer-title">
          {viewerJob ? `${checkpointShort(viewerJob.settings.model)} · ${viewerJob.settings.width}×${viewerJob.settings.height}${isVideo && viewerJob.settings.seconds ? ` · ${viewerJob.settings.seconds} s` : ''}` : 'Image viewer'}
        </strong>

        {viewerJob && viewerImage && (
          <ImageControls job={viewerJob} image={viewerImage} imageBusy={imageBusy} onUpdate={onUpdate} />
        )}

        {canRevise && (
          <button onClick={() => setMode(mode === 'revise' ? 'view' : 'revise')}
            className={mode === 'revise' ? 'selected' : ''}>
            <WandSparkles size={15}/> Revise
          </button>
        )}

        {canRevise && videoAvailable && (
          <button onClick={() => setMode(mode === 'animate' ? 'view' : 'animate')}
            className={mode === 'animate' ? 'selected' : ''}>
            <Clapperboard size={15}/> Animate
          </button>
        )}

        {before && (
          <button onClick={() => setMode(mode === 'compare' ? 'view' : 'compare')}
            className={mode === 'compare' ? 'selected' : ''}>
            <Columns2 size={15}/> Before/After
          </button>
        )}

        {mode === 'view' && !isVideo && <div className="button-group" role="group" aria-label="Zoom">
          <button onClick={() => setZoomed(false)} className={!zoomed ? 'selected' : ''} aria-pressed={!zoomed}>
            Fit
          </button>

          <button onClick={() => setZoomed(true)} className={zoomed ? 'selected' : ''} aria-pressed={zoomed}>
            100%
          </button>
        </div>}

        {viewerImage && (
          <a className="secondary" href={viewerImage} download>
            <Download size={16}/> Save
          </a>
        )}

        <button className="icon ghost" onClick={() => viewerRef.current?.close()} aria-label="Close viewer" title="Close (Esc)">
          <X size={18}/>
        </button>
      </div>

      <div className="viewer-body">
        {mode === 'revise' && viewerJob && viewerImage
          ? <RevisePanel
              key={viewerImage} job={viewerJob} image={viewerImage}
              onCancel={() => setMode('view')}
              onQueued={message => { onNotice(message); setMode('view') }}/>
          : mode === 'animate' && viewerJob && viewerImage
            ? <AnimatePanel key={viewerImage} job={viewerJob} image={viewerImage}
                onCancel={() => setMode('view')}
                onQueued={message => { onNotice(message); setMode('view') }}/>
          : mode === 'compare' && before && viewerImage
            ? <div className="viewer-content">
                <CompareSlider key={viewerImage} before={before} after={viewerImage}/>
              </div>
            : <>
              <div className={'viewer-content' + (zoomed ? ' zoomed' : '')}>
                {viewerImage && (isVideo
                  ? <video key={viewerImage} src={viewerImage} controls loop autoPlay muted playsInline preload="metadata"
                      aria-label="Video preview"/>
                  : <img src={viewerImage} alt="Image preview" onClick={() => setZoomed(!zoomed)}/>)}
              </div>
              {viewerJob && isVideo && <VideoInfo job={viewerJob} onNotice={onNotice}/>}
              {viewerJob && viewerImage && !isVideo && (
                <aside className="viewer-side">
                  <ImageInfo job={viewerJob} onNotice={onNotice}/>
                  <EvaluationPanel key={viewerImage} jobId={viewerJob.id} image={viewerImage} baseline={baseline}
                    onUsePrompt={(positive, negative) => onUsePrompt(viewerJob, positive, negative)}/>
                </aside>)}
            </>}
      </div>

      {viewerJob && viewerImage && mode !== 'revise' && mode !== 'animate' && !isVideo && (
        <RevisionStrip job={viewerJob} image={viewerImage} onOpen={onOpen}/>
      )}
    </dialog>
  )
}
