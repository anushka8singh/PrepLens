import { useEffect, useRef } from 'react'
import { Navigate } from 'react-router'

import { isMissing } from '../api/client'
import type { Repo } from '../api/repos'
import { ButtonLink } from '../components/Button'
import { LoadError } from '../components/LoadError'
import { Waiting } from '../components/Waiting'
import { WorkFailed } from '../components/WorkFailed'
import { useRepo } from '../hooks/useRepo'
import { ErrorPage } from './ErrorPage'

/** How much of the work is done. Nearly all of the time goes into the parts. */
function percentDone({ status, chunks_done, chunks_total }: Repo): number {
  if (status === 'fetching') return 4
  if (status === 'chunking' || chunks_total === 0) return 10
  return Math.round(10 + (chunks_done / chunks_total) * 85)
}

/** Waits until the repo is ready, then opens the confirm page. */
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
      <title>Getting to know your project | PrepLens</title>
      <h1 ref={heading} tabIndex={-1} className="text-3xl font-bold outline-none">
        Getting to know your project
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
        <Waiting
          title={`${repo.owner}/${repo.name}`}
          percent={percentDone(repo)}
          text="A small project takes a minute or two, a large one 10 minutes or more. You can leave this page: you will find it under your saved projects."
        />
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
