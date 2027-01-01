import type { ReactNode } from 'react'

type Props = { children: ReactNode; className?: string }

/** A white sheet on the page. */
export function Card({ children, className = '' }: Props) {
  return (
    <div className={`on-light rounded-card bg-surface p-5 shadow-sheet sm:p-8 ${className}`}>
      {children}
    </div>
  )
}
