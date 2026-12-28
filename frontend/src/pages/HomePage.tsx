import { useQuery } from '@tanstack/react-query'

import { getHealth } from '../api/health'
import { StatusMessage } from '../components/StatusMessage'

/** A connection check for now. The landing page (task 3.2) replaces it. */
export function HomePage() {
  const { data, isPending } = useQuery({
    queryKey: ['health'],
    queryFn: getHealth,
    retry: false,
  })

  return (
    <div className="flex max-w-xl flex-col gap-4">
      <title>PrepLens</title>
      <h1 className="text-2xl font-semibold">PrepLens</h1>
      {isPending ? (
        <StatusMessage>Checking...</StatusMessage>
      ) : data?.status === 'ok' ? (
        <StatusMessage tone="success">Backend connected</StatusMessage>
      ) : (
        <StatusMessage tone="error">Backend not reachable</StatusMessage>
      )}
    </div>
  )
}
