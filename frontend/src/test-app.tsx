import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { createMemoryRouter, type RouteObject } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { vi } from 'vitest'

import { createQueryClient } from './api/queryClient'
import { routes } from './routes'

export const USER = { id: '1', username: 'asha', email: 'asha@example.com' }

export const json = (body: unknown, status = 200) => () => Response.json(body, { status })
export const apiError = (status: number, code: string, message = 'Message') =>
  json({ error: { code, message } }, status)
export const noContent = () => new Response(null, { status: 204 })

export const loggedIn = json(USER)
export const notLoggedIn = apiError(401, 'NOT_LOGGED_IN')

/** Fake answers of the backend, by "METHOD /path". A test can change them later. */
export type Answers = Record<string, () => Response | Promise<Response>>

/** Opens the app at a path, for tests only. */
export function open(path: string, answers: Answers, used: RouteObject[] = routes) {
  const fetchMock = vi.fn(async (url: string, init: RequestInit) => {
    const key = `${init.method} ${url.replace('/api', '')}`
    if (!answers[key]) throw new Error(`No answer for ${key}`)
    return answers[key]()
  })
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
  /** The JSON bodies sent to one endpoint. */
  const sent = (key: string) =>
    fetchMock.mock.calls
      .filter(([url, init]) => `${init.method} ${url.replace('/api', '')}` === key)
      .map(([, init]) => (init.body ? JSON.parse(init.body as string) : undefined))
  return { router, sent }
}

export const heading = (name: string) => screen.findByRole('heading', { level: 1, name })
