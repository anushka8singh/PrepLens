import { Card } from './Card'
import { FunLines } from './FunLines'

type Props = {
  title: string
  /** How long it takes and if the user can leave. */
  text: string
  /** From 0 to 100, when it is known. */
  percent?: number
}

const lines = [88, 120, 70, 112, 96]

/** For slow work on the server, such as reading a resume. */
export function Waiting({ title, text, percent }: Props) {
  return (
    <Card className="lg:px-16 lg:py-20">
      <div className="flex flex-col gap-6 sm:flex-row sm:items-center sm:gap-10 lg:gap-20">
        <svg aria-hidden="true" viewBox="0 0 190 160" className="w-44 shrink-0 lg:w-80" fill="none">
          <rect x="4" y="4" width="146" height="152" rx="12" fill="var(--color-accent-soft)" />
          {lines.map((width, index) => (
            <rect
              key={width}
              x="17"
              y={26 + index * 24}
              width={width}
              height="9"
              rx="4.5"
              fill={index === 1 ? 'var(--color-marker)' : 'var(--color-surface)'}
            />
          ))}
          <g className="motion-safe:animate-scan">
            <path d="M84 84l20 20" stroke="var(--color-ink)" strokeWidth="9" strokeLinecap="round" />
            <circle cx="62" cy="62" r="29" fill="#fff" fillOpacity="0.45" />
            <circle cx="62" cy="62" r="29" stroke="var(--color-accent)" strokeWidth="7" />
          </g>
        </svg>
        <div className="min-w-0 flex-1">
          {/* Only this is read out. The fun lines would interrupt all the time. */}
          <p role="status" className="mb-3 text-2xl font-bold lg:text-4xl tracking-tight break-words">
            {title}
          </p>
          <FunLines />
          {percent !== undefined && (
            <div
              role="progressbar"
              aria-label="Progress"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={percent}
              className="mt-3 h-2.5 overflow-hidden rounded-full bg-line"
            >
              <div
                className="h-full rounded-full bg-accent motion-safe:transition-[width] motion-safe:duration-700"
                style={{ width: `${percent}%` }}
              />
            </div>
          )}
          <p className="mt-4 max-w-prose text-muted">{text}</p>
        </div>
      </div>
    </Card>
  )
}
