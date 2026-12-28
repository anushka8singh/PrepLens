import type { RouteObject } from 'react-router'

import { Layout } from './components/Layout'
import { RequireLogin } from './components/RequireLogin'
import { ErrorPage } from './pages/ErrorPage'
import { HomePage } from './pages/HomePage'
import { PlaceholderPage } from './pages/PlaceholderPage'

const publicNav = [
  { to: '/login', text: 'Log in' },
  { to: '/signup', text: 'Sign up' },
]
const userNav = [
  { to: '/dashboard', text: 'Dashboard' },
  { to: '/settings', text: 'Settings' },
]

/** Every screen from "User flow and screens" in docs/design.md. */
export const routes: RouteObject[] = [
  {
    errorElement: (
      <main className="mx-auto max-w-6xl p-6">
        <ErrorPage
          title="Something went wrong"
          message="This page stopped working. Please open it again."
        />
      </main>
    ),
    children: [
      {
        element: <Layout home="/" nav={publicNav} />,
        children: [
          { path: '/', element: <HomePage /> },
          { path: '/signup', element: <PlaceholderPage title="Sign up" /> },
          { path: '/login', element: <PlaceholderPage title="Log in" /> },
          {
            path: '/forgot-password',
            element: <PlaceholderPage title="Forgot password" />,
          },
          {
            path: '/reset-password',
            element: <PlaceholderPage title="Set a new password" />,
          },
          {
            path: '*',
            element: (
              <ErrorPage
                title="Page not found"
                message="There is no page at this address."
              />
            ),
          },
        ],
      },
      {
        // Everything in here needs a login.
        element: <RequireLogin />,
        children: [
          {
            element: <Layout home="/dashboard" nav={userNav} />,
            children: [
              {
                path: '/dashboard',
                element: <PlaceholderPage title="Dashboard" />,
              },
              {
                path: '/new/resume',
                element: <PlaceholderPage title="Resume interview" />,
              },
              {
                path: '/new/project',
                element: <PlaceholderPage title="Project interview" />,
              },
              {
                path: '/new/:type/:id/confirm',
                element: <PlaceholderPage title="Confirm details" />,
              },
              {
                path: '/interview/:sessionId',
                element: <PlaceholderPage title="Interview" />,
              },
              {
                path: '/interview/:sessionId/report',
                element: <PlaceholderPage title="Report" />,
              },
              {
                path: '/settings',
                element: <PlaceholderPage title="Settings" />,
              },
            ],
          },
        ],
      },
    ],
  },
]
