import { formatScore } from '../format'

type Props = {
  score: number
  /** A text size, which also sets the size of the lens. */
  className?: string
  handle?: boolean
}

/** A score inside a lens. The ring fills up with the score. */
export function ScoreLens({ score, className = '', handle = false }: Props) {
  const percent = Math.min(100, Math.max(0, score))
  return (
    <span className={`relative inline-grid size-[3.1em] shrink-0 place-items-center ${className}`}>
      <svg
        aria-hidden="true"
        viewBox="0 0 100 100"
        className="absolute inset-0 size-full overflow-visible"
        fill="none"
      >
        {handle && (
          <path d="M90 90l16 16" stroke="var(--color-ink)" strokeWidth="13" strokeLinecap="round" />
        )}
        {/* A white edge, so the blue ring also shows on blue. */}
        <circle cx="50" cy="50" r="54" fill="#fff" />
        <circle cx="50" cy="50" r="45" fill="#fff" stroke="var(--color-line)" strokeWidth="9" />
        {percent > 0 && (
          <circle
            cx="50"
            cy="50"
            r="45"
            pathLength="100"
            stroke="var(--color-accent)"
            strokeWidth="9"
            strokeDasharray={`${percent} 100`}
            transform="rotate(-90 50 50)"
          />
        )}
      </svg>
      <span className="relative font-bold tracking-tight text-ink tabular-nums">
        {formatScore(score)}
      </span>
    </span>
  )
}
