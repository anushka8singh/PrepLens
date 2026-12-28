import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { createMemoryRouter, type RouteObject } from 'react-router'
import { RouterProvider } from 'react-router/dom'

import { createQueryClient } from './api/queryClient'
import { routes } from './routes'

export const USER = { id: '1', username: 'asha', email: 'asha@example.com' }

export const json = (body: unknown, status = 200) => () => Response.json(body, { status })
export const apiError = (status: number, code: string, message = 'Message') =>
  json({ error: { code, message } }, status)
export const noContent = () => new Response(null, { status: 204 })

export const loggedIn = json(USER)
export const notLoggedIn = apiError(401, 'NOT_LOGGED_IN')

/**
 * Fake answers of the backend, by "METHOD /path". A test can change them later.
 * Each one gets the body of the request.
 */
export type Answers = Record<string, (body?: any) => Response | Promise<Response>>

const readBody = ({ body }: RequestInit) => (typeof body === 'string' ? JSON.parse(body) : body)

/** Opens the app at a path, for tests only. */
export function open(path: string, answers: Answers, used: RouteObject[] = routes) {
  const fetchMock = vi.fn(async (url: string, init: RequestInit) => {
    const key = `${init.method} ${url.replace('/api', '')}`
    if (!answers[key]) throw new Error(`No answer for ${key}`)
    return answers[key](readBody(init))
  })
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('scrollTo', () => {}) // jsdom has no scrolling

  const client = createQueryClient()
  const defaults = client.getDefaultOptions()
  client.setDefaultOptions({ ...defaults, queries: { ...defaults.queries, retryDelay: 0 } })
  const router = createMemoryRouter(used, { initialEntries: [path] })
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  /** The bodies sent to one endpoint. */
  const sent = (key: string) =>
    fetchMock.mock.calls
      .filter(([url, init]) => `${init.method} ${url.replace('/api', '')}` === key)
      .map(([, init]) => readBody(init))
  return { router, sent }
}

export const heading = (name: string) => screen.findByRole('heading', { level: 1, name })
