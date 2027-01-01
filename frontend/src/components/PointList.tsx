import type { ReactNode } from 'react'

import type { PointResult, PointStatus } from '../api/report'

// Each status has its own words and its own shape, so nobody needs the colours.
const statuses: Record<PointStatus, { text: string; badge: string; icon: ReactNode }> = {
  covered: {
    text: 'Covered',
    badge: 'bg-marker text-ink',
    icon: <path d="M7 12.5l3.5 3.5 6.5-7.5" />,
  },
  partial: {
    text: 'Partly covered',
    badge: 'bg-surface text-ink ring-2 ring-inset ring-marker-dark',
    icon: <path d="M7.5 12h9" />,
  },
  missing: {
    text: 'Missing',
    badge: 'bg-danger-soft text-danger',
    icon: <path d="M8 8l8 8M16 8l-8 8" />,
  },
}

type Props = {
  points: PointResult[]
  /** Also show the words of the answer that each mark is based on. */
  quotes?: boolean
}

export function PointList({ points, quotes = true }: Props) {
  return (
    <ul className="flex flex-col gap-3.5">
      {points.map(({ point, status, quote }) => {
        const { text, badge, icon } = statuses[status]
        return (
          <li key={point} className="flex gap-3">
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              className={`size-7 shrink-0 rounded-full ${badge}`}
              fill="none"
              stroke="currentColor"
              strokeWidth="2.5"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              {icon}
            </svg>
            <div className="min-w-0 pt-0.5 break-words">
              <span className="font-bold">{text}:</span> {point}
              {quotes && quote && <p className="text-muted">You said: “{quote}”</p>}
            </div>
          </li>
        )
      })}
    </ul>
  )
}
