/** A lens over a marked line, and the name. */
export function Logo() {
  return (
    <span className="inline-flex items-center gap-2.5 text-xl font-bold tracking-tight">
      <svg aria-hidden="true" viewBox="0 0 32 32" className="size-8" fill="none">
        <path d="M21 21l7 7" stroke="currentColor" strokeWidth="4" strokeLinecap="round" />
        <circle cx="14" cy="14" r="10.5" fill="#fff" />
        <path d="M5 14h18" stroke="var(--color-marker)" strokeWidth="6.5" />
        <circle cx="14" cy="14" r="10.5" stroke="currentColor" strokeWidth="3" />
      </svg>
      PrepLens
    </span>
  )
}
