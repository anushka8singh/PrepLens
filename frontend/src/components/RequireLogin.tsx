import { Navigate, Outlet, useLocation } from 'react-router'

import { useCurrentUser } from '../hooks/useCurrentUser'
import { Button } from './Button'
import { StatusMessage } from './StatusMessage'

/**
 * Shows the pages inside it only to a logged-in user. This is for a good
 * experience, not for safety: the backend checks the login on every request.
 */
export function RequireLogin() {
  const { data: user, error, isFetching, refetch } = useCurrentUser()
  const { pathname } = useLocation()

  if (user) return <Outlet />

  // The login page uses "from" to bring the user back here.
  if (user === null) return <Navigate to="/login" replace state={{ from: pathname }} />

  if (error && !isFetching) {
    return (
      <div className="mx-auto flex max-w-xl flex-col items-start gap-4 p-6">
        <StatusMessage tone="error">{error.message}</StatusMessage>
        <Button onClick={() => refetch()}>Try again</Button>
      </div>
    )
  }

  return (
    <p role="status" className="p-6 text-muted">
      Loading...
    </p>
  )
}
