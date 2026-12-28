import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { isMissing } from '../api/client'
import { POLL_MS } from '../api/queryClient'
import { getSession, isWorking, retrySession } from '../api/sessions'

/** The status of one interview. Asks again while the server is working on it. */
export function useSession(id: string) {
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
  return { session, error, refetch, retry }
}
