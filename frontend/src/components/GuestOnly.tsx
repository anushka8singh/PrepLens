import { Navigate, Outlet, useLocation } from 'react-router'

import { useCurrentUser } from '../hooks/useCurrentUser'

/** For login and signup. A logged-in user goes on to the page they wanted. */
export function GuestOnly() {
  const { data: user } = useCurrentUser()
  const { state } = useLocation()

  if (user) return <Navigate to={state?.from ?? '/dashboard'} replace />
  return <Outlet />
}
