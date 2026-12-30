import { useEffect, useRef } from 'react'
import { Navigate } from 'react-router'

import { isMissing } from '../api/client'
import type { Repo } from '../api/repos'
import { ButtonLink } from '../components/Button'
import { Card } from '../components/Card'
import { LoadError } from '../components/LoadError'
import { Progress } from '../components/Progress'
import { WorkFailed } from '../components/WorkFailed'
import { useRepo } from '../hooks/useRepo'
import { ErrorPage } from './ErrorPage'

const STEPS = [
  'Get the code from GitHub',
  'Split it into parts',
  'Prepare the parts for search',
  'Describe the project',
]

/** The number of the step in STEPS. The description comes after the last part. */
function currentStep({ status, chunks_done, chunks_total }: Repo): number {
  if (status === 'fetching') return 0
  if (status === 'chunking') return 1
  return chunks_total > 0 && chunks_done === chunks_total ? 3 : 2
}

/** Shows the steps until the repo is ready, then opens the confirm page. */
export function RepoProgress({ id }: { id: string }) {
  const { repo, error, refetch, retry } = useRepo(id)
  const heading = useRef<HTMLHeadingElement>(null)
  // The form before this is gone, and its button had the focus.
  useEffect(() => heading.current?.focus(), [])

  if (isMissing(error)) {
    return <ErrorPage title="Project not found" message="Please add your project again." />
  }
  if (repo?.status === 'ready') return <Navigate to={`/new/project/${id}/confirm`} replace />

  return (
    <div className="flex flex-col gap-6">
      <title>Reading your project | PrepLens</title>
      <h1 ref={heading} tabIndex={-1} className="text-2xl font-semibold outline-none">
        Reading your project
      </h1>
      {repo?.status === 'failed' ? (
        <WorkFailed
          message={repo.error ?? 'We could not read this repo.'}
          busy={retry.isPending}
          retryError={retry.error?.message}
          onRetry={() => retry.mutate()}
        >
          <ButtonLink to="/new/project" variant="secondary">
            Use another repo
          </ButtonLink>
        </WorkFailed>
      ) : repo ? (
        <Steps repo={repo} />
      ) : error ? (
        <LoadError message={error.message} onRetry={refetch} />
      ) : (
        <p role="status" className="text-muted">
          Loading...
        </p>
      )}
    </div>
  )
}

function Steps({ repo }: { repo: Repo }) {
  const current = currentStep(repo)

  return (
    <Card className="flex max-w-xl flex-col gap-5">
      <p className="font-semibold break-words">
        {repo.owner}/{repo.name}
      </p>
      {/* Read out when the step changes, but not for every single part. */}
      <p role="status" className="sr-only">
        Step {current + 1} of {STEPS.length}: {STEPS[current]}
      </p>
      <ol className="flex flex-col gap-3">
        {STEPS.map((step, index) => (
          <li
            key={step}
            aria-current={index === current ? 'step' : undefined}
            className="flex items-center gap-3 text-muted aria-[current=step]:font-semibold aria-[current=step]:text-ink"
          >
            <StepIcon state={index < current ? 'done' : index === current ? 'current' : 'next'} />
            <span>
              {step}
              {index < current && <span className="sr-only"> (done)</span>}
            </span>
          </li>
        ))}
      </ol>
      {current === 2 && repo.chunks_total > 0 && (
        <Progress label="Parts" value={repo.chunks_done} max={repo.chunks_total} />
      )}
      <p className="text-muted">
        A small project takes a minute or two, a large one 10 minutes or more. You can leave
        and come back later: add the same link again to continue here.
      </p>
    </Card>
  )
}

function StepIcon({ state }: { state: 'done' | 'current' | 'next' }) {
  if (state === 'current') {
    return (
      <span
        aria-hidden="true"
        className="size-5 shrink-0 rounded-full border-3 border-line border-t-accent motion-safe:animate-spin"
      />
    )
  }
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      className={`size-5 shrink-0 ${state === 'done' ? 'text-success' : 'text-line'}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="2.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {state === 'done' ? <path d="M5 12.5l4.5 4.5L19 7.5" /> : <circle cx="12" cy="12" r="9" />}
    </svg>
  )
}
