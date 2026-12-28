import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router'

import { isMissing } from '../api/client'
import { POLL_MS } from '../api/queryClient'
import { getResume, retryResume } from '../api/resumes'
import { ButtonLink } from '../components/Button'
import { LoadError } from '../components/LoadError'
import { Waiting } from '../components/Waiting'
import { WorkFailed } from '../components/WorkFailed'
import { ConfirmForm } from './ConfirmForm'
import { ErrorPage } from './ErrorPage'

/** Waits until the resume has been read, then shows what was found in it. */
export function ConfirmPage() {
  const id = useParams().id!
  const client = useQueryClient()
  const { data: resume, error, refetch } = useQuery({
    queryKey: ['resume', id],
    queryFn: ({ signal }) => getResume(id, signal),
    refetchInterval: ({ state }) =>
      state.data?.status === 'processing' && !isMissing(state.error) ? POLL_MS : false,
  })
  const retry = useMutation({
    mutationFn: () => retryResume(id),
    // Also after an error: another tab may have started the work already.
    onSettled: () => client.invalidateQueries({ queryKey: ['resume', id] }),
  })

  if (isMissing(error)) {
    return <ErrorPage title="Resume not found" message="Please upload your resume again." />
  }

  return (
    <div className="flex flex-col gap-6">
      <title>Check your details | PrepLens</title>
      <h1 className="text-2xl font-semibold">Check your details</h1>
      {resume?.status === 'ready' ? (
        <ConfirmForm key={id} resume={resume} />
      ) : resume?.status === 'failed' ? (
        <WorkFailed
          message={resume.error ?? 'We could not read this resume.'}
          busy={retry.isPending}
          retryError={retry.error?.message}
          onRetry={() => retry.mutate()}
        >
          <ButtonLink to="/new/resume" variant="secondary">
            Upload another resume
          </ButtonLink>
        </WorkFailed>
      ) : error && !resume ? (
        <LoadError message={error.message} onRetry={refetch} />
      ) : resume ? (
        <Waiting
          title="Reading your resume..."
          text="This can take a minute or two. Please keep this page open."
        />
      ) : (
        <p role="status" className="text-muted">
          Loading...
        </p>
      )}
    </div>
  )
}
