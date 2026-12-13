import { forwardRef, useImperativeHandle, useRef, useState } from 'react'
import type { PointerEvent } from 'react'

type MaskEdit = Stroke | HTMLCanvasElement

type Stroke = { erase: boolean; size: number; points: [number, number][] }

export type MaskCanvasHandle = {
  /** Grayscale PNG (white = repaint) at the image's native size, base64 without prefix; null if empty. */
  exportMask: () => string | null
  applyMask: (image: HTMLImageElement) => void
  undo: () => void
  redo: () => void
  clear: () => void
}

type Props = {
  src: string
  width: number
  height: number
  brush: number
  erase: boolean
  onHistoryChange: (state: { canUndo: boolean; canRedo: boolean; empty: boolean }) => void
}

const OVERLAY = 'rgb(255, 64, 96)'

/**
 * Brush/eraser mask editor over an image. Strokes are kept as vectors and
 * replayed, so undo/redo costs no pixel snapshots (a 2048px mask is 16 MB each).
 */
export const MaskCanvas = forwardRef<MaskCanvasHandle, Props>(function MaskCanvas(
  { src, width, height, brush, erase, onHistoryChange }, ref,
) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const strokes = useRef<MaskEdit[]>([])
  const undone = useRef<MaskEdit[]>([])
  const drawing = useRef<Stroke | null>(null)
  const activePointer = useRef<number | null>(null)
  const [cursor, setCursor] = useState<{ x: number; y: number; r: number } | null>(null)

  function paint(ctx: CanvasRenderingContext2D, stroke: Stroke) {
    ctx.globalCompositeOperation = stroke.erase ? 'destination-out' : 'source-over'
    ctx.strokeStyle = ctx.fillStyle = OVERLAY
    ctx.lineWidth = stroke.size
    ctx.lineCap = ctx.lineJoin = 'round'
    const [first, ...rest] = stroke.points
    ctx.beginPath()
    ctx.arc(first[0], first[1], stroke.size / 2, 0, Math.PI * 2)
    ctx.fill()
    if (rest.length) {
      ctx.beginPath()
      ctx.moveTo(first[0], first[1])
      for (const [x, y] of rest) ctx.lineTo(x, y)
      ctx.stroke()
    }
  }

  function redraw() {
    const ctx = canvas.current?.getContext('2d')
    if (!ctx) return
    ctx.globalCompositeOperation = 'source-over'
    ctx.clearRect(0, 0, width, height)
    for (const edit of strokes.current) {
      if (edit instanceof HTMLCanvasElement) {
        ctx.globalCompositeOperation = 'source-over'
        ctx.clearRect(0, 0, width, height)
        ctx.drawImage(edit, 0, 0)
      } else paint(ctx, edit)
    }
    notify()
  }

  function notify() {
    onHistoryChange({
      canUndo: strokes.current.length > 0,
      canRedo: undone.current.length > 0,
      empty: !strokes.current.some(s => s instanceof HTMLCanvasElement || !s.erase),
    })
  }

  function cancelStroke(pointerId: number) {
    if (activePointer.current !== pointerId) return
    activePointer.current = null
    drawing.current = null
    setCursor(null)
    redraw()
  }

  function point(e: PointerEvent<HTMLCanvasElement>): [number, number] {
    const rect = e.currentTarget.getBoundingClientRect()
    return [(e.clientX - rect.left) * width / rect.width, (e.clientY - rect.top) * height / rect.height]
  }

  function scale(e: PointerEvent<HTMLCanvasElement>) {
    return width / e.currentTarget.getBoundingClientRect().width
  }

  useImperativeHandle(ref, () => ({
    applyMask(image) {
      if (drawing.current || image.naturalWidth !== width || image.naturalHeight !== height) {
        throw new Error('Mask does not match the editor')
      }
      const overlay = document.createElement('canvas')
      overlay.width = width
      overlay.height = height
      const ctx = overlay.getContext('2d')
      if (!ctx) throw new Error('Mask canvas is unavailable')
      ctx.drawImage(image, 0, 0)
      const pixels = ctx.getImageData(0, 0, width, height)
      for (let i = 0; i < pixels.data.length; i += 4) {
        pixels.data[i + 3] = pixels.data[i]
        pixels.data[i] = 255
        pixels.data[i + 1] = 64
        pixels.data[i + 2] = 96
      }
      ctx.putImageData(pixels, 0, 0)
      // Keep at most three full-size imported masks in the undo history.
      const imports = strokes.current.flatMap((edit, index) => edit instanceof HTMLCanvasElement ? [index] : [])
      if (imports.length >= 3) strokes.current.splice(0, imports[1])
      strokes.current.push(overlay)
      undone.current = []
      redraw()
    },
    undo() {
      const stroke = strokes.current.pop()
      if (stroke) undone.current.push(stroke)
      redraw()
    },
    redo() {
      const stroke = undone.current.pop()
      if (stroke) strokes.current.push(stroke)
      redraw()
    },
    clear() {
      // Undoable: the cleared strokes go to the redo stack in reverse order.
      undone.current = [...strokes.current].reverse()
      strokes.current = []
      redraw()
    },
    exportMask() {
      const source = canvas.current?.getContext('2d')?.getImageData(0, 0, width, height)
      if (!source) return null
      const out = document.createElement('canvas')
      out.width = width
      out.height = height
      const ctx = out.getContext('2d')
      if (!ctx) return null
      const mask = ctx.createImageData(width, height)
      let painted = false
      for (let i = 3; i < source.data.length; i += 4) {
        const value = source.data[i]  // stroke coverage lives in the alpha channel
        if (value >= 128) painted = true
        mask.data[i - 3] = mask.data[i - 2] = mask.data[i - 1] = value
        mask.data[i] = 255
      }
      if (!painted) return null
      ctx.putImageData(mask, 0, 0)
      return out.toDataURL('image/png').split(',', 2)[1]
    },
  }))

  return (
    <div className="mask-editor">
      <img src={src} alt="Image to revise" draggable={false}/>
      <canvas
        ref={canvas} width={width} height={height} aria-label="Mask: paint the area to repaint"
        onPointerDown={e => {
          if (e.button !== 0 || activePointer.current !== null) return
          e.currentTarget.setPointerCapture(e.pointerId)
          activePointer.current = e.pointerId
          drawing.current = { erase, size: brush, points: [point(e)] }
          const ctx = e.currentTarget.getContext('2d')
          if (ctx) paint(ctx, drawing.current)
        }}
        onPointerMove={e => {
          if (activePointer.current !== null && activePointer.current !== e.pointerId) return
          const [x, y] = point(e)
          setCursor({ x: x / width * 100, y: y / height * 100, r: brush / scale(e) })
          const stroke = drawing.current
          if (!stroke) return
          stroke.points.push([x, y])
          const ctx = e.currentTarget.getContext('2d')
          if (ctx) paint(ctx, { ...stroke, points: stroke.points.slice(-2) })
        }}
        onPointerUp={e => {
          if (activePointer.current !== e.pointerId) return
          activePointer.current = null
          if (drawing.current) {
            strokes.current.push(drawing.current)
            undone.current = []
          }
          drawing.current = null
          // Replay from history so the canvas (and the exported mask) is exactly what undo/redo reproduce.
          redraw()
        }}
        onPointerCancel={e => cancelStroke(e.pointerId)}
        onLostPointerCapture={e => cancelStroke(e.pointerId)}
        onPointerLeave={() => setCursor(null)}
      />
      {cursor && <span className="mask-cursor" style={{
        left: `${cursor.x}%`, top: `${cursor.y}%`, width: cursor.r, height: cursor.r,
      }}/>}
    </div>
  )
})
