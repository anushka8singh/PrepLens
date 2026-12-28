import type { RouteObject } from 'react-router'

import { GuestOnly } from './components/GuestOnly'
import { Layout } from './components/Layout'
import { RequireLogin } from './components/RequireLogin'
import { ConfirmPage } from './pages/ConfirmPage'
import { DashboardPage } from './pages/DashboardPage'
import { ErrorPage } from './pages/ErrorPage'
import { InterviewPage } from './pages/InterviewPage'
import { LandingPage } from './pages/LandingPage'
import { LoginPage } from './pages/LoginPage'
import { PlaceholderPage } from './pages/PlaceholderPage'
import { SignupPage } from './pages/SignupPage'
import { UploadPage } from './pages/UploadPage'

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
        element: <Layout />,
        children: [
          { path: '/', element: <LandingPage /> },
          {
            element: <GuestOnly />,
            children: [
              { path: '/signup', element: <SignupPage /> },
              { path: '/login', element: <LoginPage /> },
            ],
          },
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
            element: <Layout />,
            children: [
              { path: '/dashboard', element: <DashboardPage /> },
              { path: '/new/resume', element: <UploadPage /> },
              {
                path: '/new/project',
                element: <PlaceholderPage title="Project interview" />,
              },
              { path: '/new/resume/:id/confirm', element: <ConfirmPage /> },
              {
                path: '/new/project/:id/confirm',
                element: <PlaceholderPage title="Confirm details" />,
              },
              { path: '/interview/:sessionId', element: <InterviewPage /> },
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
