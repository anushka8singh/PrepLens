import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query'

import { ApiError } from './client'

export const CURRENT_USER_KEY = ['current-user']

/** How often to ask for the status of slow work. */
export const POLL_MS = 2000

export function createQueryClient(): QueryClient {
  // If the login ends while the app is open, any request can be the first to
  // notice. Clearing the user here makes RequireLogin show the login page.
  const onError = (error: Error) => {
    if (error instanceof ApiError && error.code === 'NOT_LOGGED_IN') {
      client.setQueryData(CURRENT_USER_KEY, null)
    }
  }

  const client = new QueryClient({
    queryCache: new QueryCache({ onError }),
    mutationCache: new MutationCache({ onError }),
    defaultOptions: {
      // "always": without internet, fail at once and say so. The default would
      // wait silently, and an answer would stay at "Saving..." for ever.
      queries: { retry: shouldRetry, networkMode: 'always' },
      mutations: { networkMode: 'always' },
    },
  })
  return client
}

/** Try again after network and server problems. A 4xx gives the same answer every time. */
function shouldRetry(failures: number, error: Error): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
    return false
  }
  return failures < 2
}
