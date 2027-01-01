import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { isMissing } from '../api/client'
import { POLL_MS } from '../api/queryClient'
import { getRepo, retryRepo, type Repo } from '../api/repos'

export const isWorking = ({ status }: Pick<Repo, 'status'>) => status !== 'ready' && status !== 'failed'

/** One repo and its progress. Asks again while the server is working on it. */
export function useRepo(id: string) {
  const client = useQueryClient()
  const { data: repo, error, refetch } = useQuery({
    queryKey: ['repo', id],
    queryFn: ({ signal }) => getRepo(id, signal),
    refetchInterval: ({ state }) =>
      state.data && isWorking(state.data) && !isMissing(state.error) ? POLL_MS : false,
  })
  const retry = useMutation({
    mutationFn: () => retryRepo(id),
    // Also after an error: another tab may have started the work already.
    onSettled: () => client.invalidateQueries({ queryKey: ['repo', id] }),
  })
  return { repo, error, refetch, retry }
}
