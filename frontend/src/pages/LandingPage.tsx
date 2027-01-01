import type { ReactNode } from 'react'

import { AnswerSheet } from '../components/AnswerSheet'
import { ButtonLink } from '../components/Button'
import { CodeBlock } from '../components/CodeBlock'
import { HowItWorks } from '../components/HowItWorks'
import { Logo } from '../components/Logo'
import { useCurrentUser } from '../hooks/useCurrentUser'

const EXAMPLE_CODE = `def find_books(db, title):
    try:
        return db.execute(QUERY, (title,)).fetchall()
    except sqlite3.Error:
        return []`

export function LandingPage() {
  const { data: user } = useCurrentUser()

  return (
    <>
      <title>PrepLens: mock interviews from your resume</title>

      {/* As high as the window without the header, so the next part starts below it. */}
      <section className="paper relative isolate overflow-hidden lg:flex lg:min-h-[calc(100svh-4.25rem)] lg:items-center">
        <div className="wide grid items-center gap-14 py-10 sm:py-14 lg:grid-cols-[1.05fr_1fr] lg:gap-16">
          <div>
            <h1 className="text-[2.6rem] leading-[1.08] font-extrabold tracking-[-0.03em] sm:text-6xl xl:text-7xl">
              Practise the interview <span className="marker-heading">your resume</span> will get you
            </h1>
            <p className="mt-6 max-w-xl text-xl leading-relaxed text-muted">
              PrepLens reads your resume or your code, asks questions about your own work and
              marks the exact words that earned you points.
            </p>
            <div className="mt-9 flex flex-wrap gap-3">
              {user ? (
                <ButtonLink to="/dashboard" className="min-h-13 px-7 text-lg">
                  Go to your dashboard
                </ButtonLink>
              ) : (
                <>
                  <ButtonLink to="/signup" className="min-h-13 px-7 text-lg">
                    Create an account
                  </ButtonLink>
                  <ButtonLink to="/login" variant="secondary" className="min-h-13 px-7 text-lg">
                    Log in
                  </ButtonLink>
                </>
              )}
            </div>
          </div>
          <div className="relative grid justify-items-center">
            <HeroShapes />
            <AnswerSheet />
          </div>
        </div>
      </section>

      <section aria-labelledby="how" className="bg-surface py-16 sm:py-24">
        <div className="wide">
          <h2 id="how" className="text-4xl font-bold sm:text-5xl">
            How it works
          </h2>
          <p className="mt-3 mb-10 text-xl text-muted">From your resume to your report in three steps.</p>
          <HowItWorks />
        </div>
      </section>

      <section aria-labelledby="questions" className="py-16 sm:py-24">
        <div className="wide">
          <h2 id="questions" className="max-w-3xl text-4xl font-bold sm:text-5xl">
            Questions about your work, not from a question bank
          </h2>
          <div className="mt-10 grid gap-6 lg:grid-cols-2">
            <Example
              look="bg-marker"
              title="One line in your resume"
              question="What did the index make faster, and what does it cost when a new book is saved?"
            >
              <p className="rounded-control bg-surface px-5 py-6 text-lg">
                Library App: made book search faster{' '}
                <span className="font-bold underline decoration-accent decoration-4 underline-offset-4">
                  with an index
                </span>
              </p>
            </Example>
            <Example
              look="on-dark bg-accent text-white"
              title="One function in your repo"
              question="What does the user see when find_books() returns an empty list after an error?"
            >
              <CodeBlock code={EXAMPLE_CODE} file="app/books.py" start_line={12} />
            </Example>
          </div>
        </div>
      </section>

      <section aria-labelledby="privacy" className="bg-ink py-16 text-white sm:py-20">
        <div className="wide grid gap-8 lg:grid-cols-[1fr_1.3fr] lg:gap-14">
          <h2 id="privacy" className="text-4xl font-bold sm:text-5xl">
            Your resume stays yours
          </h2>
          <p className="max-w-prose text-xl leading-relaxed text-white/85">
            We never save the PDF file. Phone numbers, email addresses and links are removed
            from the text we keep. Code from your repo is never run.
          </p>
        </div>
      </section>

      <footer className="bg-surface py-8">
        <div className="wide flex flex-wrap items-center justify-between gap-4">
          <Logo />
          <p className="text-muted">Mock interviews from your own work.</p>
        </div>
      </footer>
    </>
  )
}

/** A yellow sheet and a blue one behind the example, like a pile of paper. */
function HeroShapes() {
  return (
    <div aria-hidden="true" className="absolute inset-0 -z-10 mx-auto w-full max-w-xl">
      <div className="absolute inset-0 rotate-[5deg] rounded-card bg-accent" />
      <div className="absolute inset-0 -rotate-[4deg] rounded-card bg-marker" />
    </div>
  )
}

type ExampleProps = { look: string; title: string; question: string; children: ReactNode }

/** Where a question comes from, and the question. */
function Example({ look, title, question, children }: ExampleProps) {
  return (
    <div className={`flex min-w-0 flex-col justify-between gap-8 rounded-card p-6 sm:p-9 ${look}`}>
      <div>
        <h3 className="text-xl font-bold">{title}</h3>
        <div className="mt-4">{children}</div>
      </div>
      <p className="text-2xl leading-snug font-bold tracking-tight text-balance">{question}</p>
    </div>
  )
}
