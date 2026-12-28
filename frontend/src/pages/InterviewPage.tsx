import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Navigate, useParams } from 'react-router'

import { isMissing } from '../api/client'
import { POLL_MS } from '../api/queryClient'
import { getSession, isSubmitted, isWorking, retrySession } from '../api/sessions'
import { ButtonLink } from '../components/Button'
import { LoadError } from '../components/LoadError'
import { StatusMessage } from '../components/StatusMessage'
import { Waiting } from '../components/Waiting'
import { WorkFailed } from '../components/WorkFailed'
import { ErrorPage } from './ErrorPage'

/** Waits until the questions are made. Task 3.4 adds the interview itself. */
export function InterviewPage() {
  const id = useParams().sessionId!
  const client = useQueryClient()
  const { data: session, error, refetch } = useQuery({
    queryKey: ['session', id],
    queryFn: ({ signal }) => getSession(id, signal),
    refetchInterval: ({ state }) =>
      state.data && isWorking(state.data) && !isMissing(state.error) ? POLL_MS : false,
  })
  const retry = useMutation({
    mutationFn: () => retrySession(id),
    // Also after an error: another tab may have started the work already.
    onSettled: () => client.invalidateQueries({ queryKey: ['session', id] }),
  })

  if (isMissing(error)) {
    return <ErrorPage title="Interview not found" message="It may have been deleted." />
  }
  if (session && isSubmitted(session)) {
    return <Navigate to={`/interview/${id}/report`} replace />
  }

  return (
    <div className="flex flex-col gap-6">
      <title>Interview | PrepLens</title>
      <h1 className="text-2xl font-semibold">Interview</h1>
      {!session ? (
        error ? (
          <LoadError message={error.message} onRetry={refetch} />
        ) : (
          <p role="status" className="text-muted">
            Loading...
          </p>
        )
      ) : session.status === 'generating' ? (
        <Waiting
          title="Making your questions..."
          text="This usually takes 1 to 4 minutes. You can leave this page: the interview is on your dashboard."
        />
      ) : session.status === 'failed' ? (
        <WorkFailed
          message={session.error ?? 'We could not make the questions.'}
          busy={retry.isPending}
          retryError={retry.error?.message}
          onRetry={() => retry.mutate()}
        >
          <ButtonLink to="/dashboard" variant="secondary">
            Back to the dashboard
          </ButtonLink>
        </WorkFailed>
      ) : (
        <div className="max-w-xl">
          <StatusMessage tone="success">
            Your {session.question_count} questions are ready. The interview screen is not
            built yet.
          </StatusMessage>
        </div>
      )}
    </div>
  )
}
