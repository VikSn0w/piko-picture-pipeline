import { useState } from 'react'

/** Before/After comparator: drag the handle (or use the arrow keys) to wipe between two images. */
export function CompareSlider({ before, after }: { before: string; after: string }) {
  const [position, setPosition] = useState(50)
  const [missing, setMissing] = useState(false)

  if (missing) {
    return <p className="compare-missing">The original image is no longer available.</p>
  }

  return (
    <div className="compare-slider">
      <img src={after} alt="After" draggable={false}/>
      <div className="compare-before" style={{ clipPath: `inset(0 ${100 - position}% 0 0)` }}>
        <img src={before} alt="Before" draggable={false} onError={() => setMissing(true)}/>
      </div>
      <span className="compare-label before">Before</span>
      <span className="compare-label after">After</span>
      <input
        type="range" min={0} max={100} step={0.5} value={position} aria-label="Before/after position"
        onChange={e => setPosition(Number(e.target.value))}/>
      <span className="compare-handle" style={{ left: `${position}%` }} aria-hidden="true"/>
    </div>
  )
}
