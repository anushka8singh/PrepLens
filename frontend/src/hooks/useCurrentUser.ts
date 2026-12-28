import { useQuery } from '@tanstack/react-query'

import { getCurrentUser } from '../api/auth'
import { CURRENT_USER_KEY } from '../api/queryClient'

export function useCurrentUser() {
  return useQuery({
    queryKey: CURRENT_USER_KEY,
    queryFn: ({ signal }) => getCurrentUser(signal),
    staleTime: 5 * 60 * 1000,
  })
}
