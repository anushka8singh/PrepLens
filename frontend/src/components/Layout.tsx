import { useEffect, useRef } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'

import { useCurrentUser } from '../hooks/useCurrentUser'
import { LogoutButton } from './LogoutButton'

const guestNav = [
  { to: '/login', text: 'Log in' },
  { to: '/signup', text: 'Sign up' },
]
const userNav = [
  { to: '/dashboard', text: 'Dashboard' },
  { to: '/settings', text: 'Settings' },
]

/** The header and page area shared by all screens. */
export function Layout() {
  const { data: user } = useCurrentUser()
  const main = useRef<HTMLElement>(null)
  const { pathname } = useLocation()
  const lastPath = useRef(pathname)

  // A new screen does not reload the page, so move the keyboard and the
  // screen reader to its start. Not on the first load: the browser does that.
  useEffect(() => {
    if (lastPath.current === pathname) return
    lastPath.current = pathname
    main.current?.focus()
    window.scrollTo(0, 0)
  }, [pathname])

  return (
    <div className="flex min-h-dvh flex-col">
      <a
        href="#main"
        className="sr-only rounded-control bg-surface font-semibold text-accent focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:px-4 focus:py-2.5"
      >
        Skip to content
      </a>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-4 px-4 py-2 sm:px-6">
          <Link
            to={user ? '/dashboard' : '/'}
            className="inline-flex min-h-11 items-center text-xl font-semibold"
          >
            PrepLens
          </Link>
          <nav aria-label="Main" className="flex flex-wrap gap-x-5">
            {(user ? userNav : guestNav).map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className="inline-flex min-h-11 items-center text-accent hover:underline aria-[current=page]:font-semibold aria-[current=page]:underline"
              >
                {item.text}
              </NavLink>
            ))}
            {user && <LogoutButton />}
          </nav>
        </div>
      </header>
      <main
        id="main"
        ref={main}
        tabIndex={-1}
        className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 outline-none sm:px-6 sm:py-8"
      >
        <Outlet />
      </main>
    </div>
  )
}
