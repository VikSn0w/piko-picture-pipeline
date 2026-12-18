import { useId, useState } from 'react'
import type { Job } from '../types'
import { apiErrorMessage } from '../services/revisions'
import { estimateSeconds, requestAnimate, videoFps, type VideoQuality } from '../services/video'

const SECONDS = [2, 3, 4, 5] as const

/** Image to video: describe the movement, pick the length and quality. The image is kept; the video is a new item. */
export function AnimatePanel({ job, image, onQueued, onCancel }: {
  job: Job
  image: string
  onQueued: (message: string) => void
  onCancel: () => void
}) {
  const lengthName = useId()
  const qualityName = useId()
  const [prompt, setPrompt] = useState('')
  const [seconds, setSeconds] = useState<number>(5)
  const [quality, setQuality] = useState<VideoQuality>('standard')
  const [smooth, setSmooth] = useState(true)
  const [variations, setVariations] = useState(1)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const wait = estimateSeconds(seconds, quality, smooth) * variations

  async function submit() {
    setError('')
    setPending(true)
    try {
      await requestAnimate(job.id, image, { prompt, seconds, quality, smooth, variations })
      onQueued(variations > 1 ? `${variations} videos added to the queue` : 'Video added to the queue')
    } catch (reason) {
      setError(apiErrorMessage(reason, 'Could not queue the video.'))
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="revise-panel">
      <div className="revise-canvas"><img src={image} alt="Image to animate"/></div>
      <aside className="revise-controls" aria-label="Video settings">
        <div className="revise-settings">
          <h3>Animate</h3>
          <p className="revise-note">Turns this image into a short video. The image is kept; the video is a new item in the Gallery.</p>

          <label>Movement
            <textarea rows={4} value={prompt} maxLength={1000} placeholder="She turns her head and smiles slightly, her hair moves in the breeze"
              onChange={e => setPrompt(e.target.value)}/>
          </label>
          <small className="revise-hint">Describe what moves, and how the camera behaves. Empty: gentle natural movement.</small>
          <ul className="revise-hint revise-tips">
            <li>One main gesture per clip. For a hand, say which one (by its place in the frame and whose it is) and how it moves: “the fist stays closed and slides straight up and down, wrist locked”.</li>
            <li>Say what must not change: “the camera does not move”, “her clothing stays as it is”.</li>
            <li>Describe the expression, or the face drifts towards a wide smile.</li>
          </ul>

          <fieldset className="revision-mode">
            <legend>Length</legend>
            <div className="segmented">
              {SECONDS.map(s => (
                <label key={s}>
                  <input type="radio" name={lengthName} checked={seconds === s} onChange={() => setSeconds(s)}/>
                  <span>{s} s</span>
                </label>
              ))}
            </div>
          </fieldset>

          <fieldset className="revision-mode">
            <legend>Quality</legend>
            <div className="segmented">
              {(['standard', 'high', 'max'] as const).map(q => (
                <label key={q}>
                  <input type="radio" name={qualityName} checked={quality === q} onChange={() => setQuality(q)}/>
                  <span>{q === 'standard' ? 'Standard' : q === 'high' ? 'High' : 'Max motion'}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <small className="revise-hint">
            {quality === 'max' ? 'Max: no speed-up. Wider, freer movement, but not sharper skin, and about six times slower. ' : ''}
            About {wait >= 120 ? `${Math.round(wait / 60)} minutes` : `${Math.round(wait / 10) * 10} seconds`} on the GPU: other jobs wait until it is done. Plays at {videoFps(smooth)} frames per second.
          </small>
          <label className="check-row">
            <input type="checkbox" checked={smooth} onChange={e => setSmooth(e.target.checked)}/>
            Smooth motion (32 fps)
          </label>
          <label>Versions
            <select value={variations} onChange={e => setVariations(Number(e.target.value))}>
              <option value={1}>1</option><option value={2}>2 (different seeds)</option><option value={3}>3 (different seeds)</option>
            </select>
          </label>
          {error && <p className="error" role="alert">{error}</p>}
        </div>
        <div className="revise-footer">
          <button type="button" className="ghost" onClick={onCancel}>Cancel</button>
          <button type="button" className="primary" disabled={pending} onClick={() => void submit()}>
            {pending ? 'Queuing…' : 'Animate'}
          </button>
        </div>
      </aside>
    </div>
  )
}
