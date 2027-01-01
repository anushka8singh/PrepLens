import type { ReactNode } from 'react'

const steps: { title: string; text: string; look: string; picture: ReactNode }[] = [
  {
    title: 'Add your resume or project',
    text: 'A text-based PDF, or the link of a public GitHub repo.',
    look: 'bg-accent-soft',
    picture: (
      <>
        <rect x="42" y="14" width="76" height="92" rx="8" fill="#fff" />
        <path d="M56 36h30M56 72h48M56 86h38" stroke="var(--color-line)" strokeWidth="7" />
        <path d="M56 54h46" stroke="var(--color-marker)" strokeWidth="12" strokeLinecap="butt" />
        <circle cx="122" cy="88" r="20" fill="var(--color-accent)" />
        <path d="M122 79v18M113 88h18" stroke="#fff" strokeWidth="4.5" />
      </>
    ),
  },
  {
    title: 'Answer 6 to 8 questions',
    text: 'Type, or listen and speak. They come from your own skills and projects.',
    look: 'bg-marker-soft',
    picture: (
      <>
        <path
          d="M34 22h92a10 10 0 0 1 10 10v44a10 10 0 0 1-10 10H72L50 104V86H34a10 10 0 0 1-10-10V32a10 10 0 0 1 10-10z"
          fill="var(--color-accent)"
        />
        <path
          d="M48 48v12M62 38v32M76 45v18M90 34v40M104 44v20M118 50v8"
          stroke="var(--color-marker)"
          strokeWidth="6"
        />
      </>
    ),
  },
  {
    title: 'Read your report',
    text: 'See what you covered, what you missed and a sample answer.',
    look: 'bg-success-soft',
    picture: (
      <>
        <rect x="26" y="14" width="84" height="92" rx="8" fill="#fff" />
        <path d="M40 36h54M40 86h34" stroke="var(--color-line)" strokeWidth="7" />
        <path d="M40 60h44" stroke="var(--color-marker)" strokeWidth="12" strokeLinecap="butt" />
        <path d="M124 92l14 14" stroke="var(--color-ink)" strokeWidth="9" />
        <circle cx="106" cy="74" r="25" fill="#fff" stroke="var(--color-accent)" strokeWidth="7" />
        <path d="M96 75l7 7 13-15" stroke="var(--color-accent)" strokeWidth="5.5" />
      </>
    ),
  },
]

/** For the landing page and for a dashboard without interviews. */
export function HowItWorks() {
  return (
    <ol className="grid gap-5 md:grid-cols-3 lg:gap-7">
      {steps.map(({ title, text, look, picture }, index) => (
        <li key={title} className={`rounded-card p-6 lg:p-8 ${look}`}>
          <div className="mb-6 grid place-items-center">
            <svg
              aria-hidden="true"
              viewBox="0 0 160 120"
              className="h-36 lg:h-44"
              fill="none"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              {picture}
            </svg>
          </div>
          <p className="text-2xl font-bold tracking-tight">
            {index + 1}. {title}
          </p>
          <p className="mt-2 max-w-prose">{text}</p>
        </li>
      ))}
    </ol>
  )
}
