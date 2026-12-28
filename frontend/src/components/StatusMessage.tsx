import type { ReactNode } from 'react'

type Tone = 'info' | 'success' | 'error'

// Each tone has its own icon, so the meaning does not depend on colour.
const tones: Record<Tone, { look: string; icon: ReactNode }> = {
  info: {
    look: 'bg-info-soft text-ink',
    icon: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 11v5M12 8v.01" />
      </>
    ),
  },
  success: {
    look: 'bg-success-soft text-success',
    icon: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  },
  error: {
    look: 'bg-danger-soft text-danger',
    icon: <path d="M12 4l9 16H3zM12 10v4M12 17v.01" />,
  },
}

type Props = { tone?: Tone; children: ReactNode }

export function StatusMessage({ tone = 'info', children }: Props) {
  const { look, icon } = tones[tone]
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`flex items-start gap-2.5 rounded-control px-3.5 py-3 ${look}`}
    >
      <svg
        aria-hidden="true"
        viewBox="0 0 24 24"
        className="mt-0.5 size-5 shrink-0"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {icon}
      </svg>
      <div className="min-w-0">{children}</div>
    </div>
  )
}
