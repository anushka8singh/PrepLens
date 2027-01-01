import { useEffect, useRef } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'

import { useCurrentUser } from '../hooks/useCurrentUser'
import { Backdrop } from './Backdrop'
import { Logo } from './Logo'
import { LogoutButton } from './LogoutButton'

const guestNav = [
  { to: '/login', text: 'Log in' },
  { to: '/signup', text: 'Sign up' },
]
const userNav = [
  { to: '/dashboard', text: 'Dashboard' },
  { to: '/settings', text: 'Settings' },
]

/** These pages have coloured areas that reach the edges of the window. */
const fullWidth = ['/', '/login', '/signup', '/forgot-password', '/reset-password']

/** The header and page area shared by all screens. */
export function Layout() {
  const { data: user } = useCurrentUser()
  const main = useRef<HTMLElement>(null)
  const { pathname } = useLocation()
  const lastPath = useRef(pathname)
  const isFull = fullWidth.includes(pathname)

  // A new screen does not reload the page, so move the keyboard and the
  // screen reader to its start. Not on the first load: the browser does that.
  useEffect(() => {
    if (lastPath.current === pathname) return
    lastPath.current = pathname
    main.current?.focus()
    window.scrollTo(0, 0)
  }, [pathname])

  return (
    <div className="isolate flex min-h-dvh flex-col">
      {!isFull && <Backdrop />}
      <a
        href="#main"
        className="sr-only rounded-control bg-surface font-semibold text-accent focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:px-4 focus:py-2.5"
      >
        Skip to content
      </a>
      <header className="bg-surface shadow-sheet">
        <div className="wide flex flex-wrap items-center justify-between gap-x-4 py-3">
          <Link
            to={user ? '/dashboard' : '/'}
            className="inline-flex min-h-11 items-center"
          >
            <Logo />
          </Link>
          <nav aria-label="Main" className="flex flex-wrap gap-x-6">
            {(user ? userNav : guestNav).map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className="inline-flex min-h-11 items-center font-semibold decoration-marker-dark decoration-3 underline-offset-8 hover:underline aria-[current=page]:underline"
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
        className={`w-full flex-1 outline-none ${isFull ? 'flex flex-col' : 'wide py-8 sm:py-10'}`}
      >
        <Outlet />
      </main>
    </div>
  )
}
