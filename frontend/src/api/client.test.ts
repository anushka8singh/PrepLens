import { expect, test, vi } from 'vitest'

import { api, ApiError } from './client'

function stubFetch(answer: Response | Error) {
  const mock = vi.fn(async (_url: string, _init: RequestInit) => {
    if (answer instanceof Error) throw answer
    return answer
  })
  vi.stubGlobal('fetch', mock)
  return mock
}

const errorBody = (code: string, message: string, status: number) =>
  Response.json({ error: { code, message } }, { status })

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  const error = await promise.catch((reason: unknown) => reason)
  expect(error).toBeInstanceOf(ApiError)
  return error as ApiError
}

test('sends JSON to /api and returns the JSON answer', async () => {
  const fetchMock = stubFetch(Response.json({ id: '1' }))

  expect(await api.post('/auth/login', { username: 'asha' })).toEqual({ id: '1' })

  const [url, init] = fetchMock.mock.calls[0]
  expect(url).toBe('/api/auth/login')
  expect(init.method).toBe('POST')
  expect(init.body).toBe('{"username":"asha"}')
  expect(init.headers).toEqual({ 'Content-Type': 'application/json' })
})

test('sends a file without setting the content type', async () => {
  const fetchMock = stubFetch(Response.json({}))
  const form = new FormData()

  await api.post('/resumes', form)

  expect(fetchMock.mock.calls[0][1].body).toBe(form)
  expect(fetchMock.mock.calls[0][1].headers).toBeUndefined()
})

test('accepts an empty 204 answer', async () => {
  stubFetch(new Response(null, { status: 204 }))
  expect(await api.delete('/sessions/1')).toBeUndefined()
})

test('reads the error format of the backend', async () => {
  stubFetch(errorBody('WRONG_LOGIN', 'Wrong username or password.', 401))
  expect(await failure(api.post('/auth/login', {}))).toMatchObject({
    status: 401,
    code: 'WRONG_LOGIN',
    message: 'Wrong username or password.',
    field: undefined,
  })
})

test('splits the field from an invalid input message', async () => {
  stubFetch(errorBody('INVALID_INPUT', 'password: Too short: use 8', 422))
  expect(await failure(api.post('/auth/signup', {}))).toMatchObject({
    field: 'password',
    message: 'Too short: use 8',
  })
})

test.each([
  ['a proxy page', () => new Response('<h1>Bad gateway</h1>', { status: 502 })],
  ['other JSON', () => Response.json({ detail: 'x' }, { status: 502 })],
  ['JSON null', () => Response.json(null, { status: 502 })],
])('gives a general message for %s', async (_name, answer) => {
  stubFetch(answer())
  expect(await failure(api.get('/health'))).toMatchObject({
    status: 502,
    code: 'SERVER_ERROR',
    message: 'Something went wrong. Please try again.',
  })
})

test('explains that the server could not be reached', async () => {
  stubFetch(new TypeError('Failed to fetch'))
  expect(await failure(api.get('/health'))).toMatchObject({
    status: 0,
    code: 'NETWORK_ERROR',
  })
})

test('does not turn a cancelled request into an error message', async () => {
  const cancelled = new Error('Aborted')
  stubFetch(cancelled)
  const signal = AbortSignal.abort()
  await expect(api.get('/health', { signal })).rejects.toBe(cancelled)
})
