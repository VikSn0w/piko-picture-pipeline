/** 3×3 grid of glass modules that light up in a spiral: the loader of the brand (no spinner). */
const ORDER = [0, 1, 2, 5, 8, 7, 6, 3, 4] // clockwise from the top-left corner, ending in the centre

export function ModuleLoader({ size = 22, label }: { size?: number; label?: string }) {
  return (
    <span className="module-loader" style={{ width: size, height: size }} role={label ? 'status' : undefined}
      aria-label={label} aria-hidden={label ? undefined : true}>
      {Array.from({ length: 9 }, (_, cell) => (
        <i key={cell} style={{ animationDelay: `${ORDER.indexOf(cell) * 110}ms` }}/>
      ))}
    </span>
  )
}
