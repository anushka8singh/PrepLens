import { Navigate, Outlet, useLocation } from 'react-router'

import { useCurrentUser } from '../hooks/useCurrentUser'
import { LoadError } from './LoadError'

/**
 * Shows the pages inside it only to a logged-in user. This is for a good
 * experience, not for safety: the backend checks the login on every request.
 */
export function RequireLogin() {
  const { data: user, error, isFetching, refetch } = useCurrentUser()
  const { pathname } = useLocation()

  if (user) return <Outlet />

  // GuestOnly uses "from" to bring the user back here.
  if (user === null) return <Navigate to="/login" replace state={{ from: pathname }} />

  if (error && !isFetching) {
    return (
      <div className="mx-auto max-w-xl p-6">
        <LoadError message={error.message} onRetry={refetch} />
      </div>
    )
  }

  return (
    <p role="status" className="p-6 text-muted">
      Loading...
    </p>
  )
}
