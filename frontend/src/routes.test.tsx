import { QueryClientProvider, useQuery } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { expect, test, vi } from 'vitest'

import { api } from './api/client'
import { createQueryClient } from './api/queryClient'
import { RequireLogin } from './components/RequireLogin'
import { routes } from './routes'

const USER = { id: '1', username: 'asha', email: 'asha@example.com' }
const loggedIn = () => Response.json(USER)
const notLoggedIn = () =>
  Response.json(
    { error: { code: 'NOT_LOGGED_IN', message: 'Please log in.' } },
    { status: 401 },
  )

function open(path: string, answers: Record<string, () => Response>, used = routes) {
  const fetchMock = vi.fn(async (url: string) => answers[url]())
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('scrollTo', () => {}) // jsdom has no scrolling
  const client = createQueryClient()
  const { retry } = client.getDefaultOptions().queries!
  client.setDefaultOptions({ queries: { retry, retryDelay: 0 } })
  const router = createMemoryRouter(used, { initialEntries: [path] })
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { router, fetchMock }
}

const heading = (name: string) => screen.findByRole('heading', { level: 1, name })

const PRIVATE = [
  ['/dashboard', 'Dashboard'],
  ['/new/resume', 'Resume interview'],
  ['/new/project', 'Project interview'],
  ['/new/resume/7/confirm', 'Confirm details'],
  ['/interview/7', 'Interview'],
  ['/interview/7/report', 'Report'],
  ['/settings', 'Settings'],
]

test.each(PRIVATE)('%s shows the login page without a login', async (path) => {
  const { router, fetchMock } = open(path, { '/api/auth/me': notLoggedIn })

  await heading('Log in')
  expect(router.state.location.pathname).toBe('/login')
  expect(router.state.location.state).toEqual({ from: path })
  expect(fetchMock).toHaveBeenCalledTimes(1)
})

test.each(PRIVATE)('%s opens for a logged-in user', async (path, title) => {
  open(path, { '/api/auth/me': loggedIn })
  await heading(title)
})

test.each([
  ['/', 'PrepLens'],
  ['/signup', 'Sign up'],
  ['/login', 'Log in'],
  ['/forgot-password', 'Forgot password'],
  ['/reset-password', 'Set a new password'],
  ['/no-such-page', 'Page not found'],
])('%s opens for everyone', async (path, title) => {
  open(path, { '/api/health': () => Response.json({ status: 'ok' }) })
  await heading(title)
})

test('a server problem shows a retry, not the login page', async () => {
  let answer = () => new Response(null, { status: 502 })
  const { router } = open('/dashboard', { '/api/auth/me': () => answer() })

  const retry = await screen.findByRole('button', { name: 'Try again' })
  expect(router.state.location.pathname).toBe('/dashboard')

  answer = loggedIn
  fireEvent.click(retry)
  await heading('Dashboard')
})

test('a login that ends while the app is open leads to the login page', async () => {
  function Sessions() {
    useQuery({ queryKey: ['sessions'], queryFn: () => api.get('/sessions') })
    return <h1>Private</h1>
  }
  open('/private', { '/api/auth/me': loggedIn, '/api/sessions': notLoggedIn }, [
    { element: <RequireLogin />, children: [{ path: '/private', element: <Sessions /> }] },
    { path: '/login', element: <h1>Log in</h1> },
  ])
  await heading('Log in')
})

test('a new screen moves the keyboard focus to its content', async () => {
  open('/dashboard', { '/api/auth/me': loggedIn })
  await heading('Dashboard')
  expect(document.activeElement).toBe(document.body)

  fireEvent.click(screen.getByRole('link', { name: 'Settings' }))
  await heading('Settings')
  expect(document.activeElement).toBe(screen.getByRole('main'))
})

test('the home page shows whether the backend is connected', async () => {
  open('/', { '/api/health': () => Response.json({ status: 'ok' }) })
  expect(await screen.findByText('Backend connected')).toBeTruthy()
})

test('the home page says when the backend is down', async () => {
  open('/', { '/api/health': () => new Response(null, { status: 502 }) })
  expect(await screen.findByText('Backend not reachable')).toBeTruthy()
})
