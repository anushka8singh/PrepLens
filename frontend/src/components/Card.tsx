import type { ReactNode } from 'react'

type Props = { children: ReactNode; className?: string }

export function Card({ children, className = '' }: Props) {
  return (
    <div
      className={`rounded-card border border-line bg-surface p-5 sm:p-7 ${className}`}
    >
      {children}
    </div>
  )
}
