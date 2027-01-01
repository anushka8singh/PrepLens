import { useQuery } from '@tanstack/react-query'
import { Navigate, useParams } from 'react-router'

import { isMissing } from '../api/client'
import { getReport } from '../api/report'
import { isSubmitted } from '../api/sessions'
import { ButtonLink } from '../components/Button'
import { LoadError } from '../components/LoadError'
import { Waiting } from '../components/Waiting'
import { WorkFailed } from '../components/WorkFailed'
import { useSession } from '../hooks/useSession'
import { ErrorPage } from './ErrorPage'
import { ReportView } from './ReportView'

/** Waits until the answers are graded, then shows the report. */
export function ReportPage() {
  const id = useParams().sessionId!
  const { session, error, refetch, retry } = useSession(id)
  const report = useQuery({
    queryKey: ['report', id],
    queryFn: ({ signal }) => getReport(id, signal),
    enabled: session?.status === 'completed',
  })

  if (isMissing(error)) {
    return <ErrorPage title="Interview not found" message="It may have been deleted." />
  }
  if (session && !isSubmitted(session)) return <Navigate to={`/interview/${id}`} replace />

  return (
    <div className="flex flex-col gap-6">
      <title>Your report | PrepLens</title>
      <h1 className="text-3xl font-bold">Your report</h1>
      {report.data ? (
        <ReportView report={report.data} />
      ) : session?.status === 'grading' ? (
        <Waiting
          title="Your report is on its way..."
          text="This can take a few minutes. You can leave this page: the report will be on your dashboard."
        />
      ) : session?.status === 'failed' ? (
        <WorkFailed
          message={session.error ?? 'We could not grade your answers. They are saved.'}
          busy={retry.isPending}
          retryError={retry.error?.message}
          onRetry={() => retry.mutate()}
        >
          <ButtonLink to="/dashboard" variant="secondary">
            Back to the dashboard
          </ButtonLink>
        </WorkFailed>
      ) : error && !session ? (
        <LoadError message={error.message} onRetry={refetch} />
      ) : report.error ? (
        <LoadError message={report.error.message} onRetry={report.refetch} />
      ) : (
        <p role="status" className="text-muted">
          Loading...
        </p>
      )}
    </div>
  )
}
