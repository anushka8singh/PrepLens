/** The only place that calls fetch. Every failure becomes an ApiError. */

export class ApiError extends Error {
  /** HTTP status, or 0 when the server could not be reached. */
  readonly status: number
  /** Code from the backend, such as WRONG_LOGIN. */
  readonly code: string
  /** The form field the message is about, only for INVALID_INPUT. */
  readonly field?: string

  constructor(status: number, code: string, message: string, field?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.field = field
  }
}

/** The thing does not exist or belongs to someone else. 422: the id in the address is not an id. */
export const isMissing = (error: unknown): boolean =>
  error instanceof ApiError && (error.status === 404 || error.status === 422)

type Options = { signal?: AbortSignal }

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  { signal }: Options = {},
): Promise<T> {
  const init: RequestInit = { method, signal }
  if (body instanceof FormData) {
    // The browser sets the content type itself, with the boundary in it.
    init.body = body
  } else if (body !== undefined) {
    init.body = JSON.stringify(body)
    init.headers = { 'Content-Type': 'application/json' }
  }

  try {
    // The login cookie goes along by itself, because /api is the same site.
    const response = await fetch(`/api${path}`, init)
    if (!response.ok) throw await readError(response)
    if (response.status === 204) return undefined as T
    return (await response.json()) as T
  } catch (error) {
    // A cancelled request is not a failure to show to the user.
    if (error instanceof ApiError || signal?.aborted) throw error
    throw new ApiError(
      0,
      'NETWORK_ERROR',
      'We could not reach the server. Check your connection and try again.',
    )
  }
}

/** Reads {"error": {"code", "message"}}. Anything else, such as a proxy's page, gets a general message. */
async function readError(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null)
  const { code, message } = body?.error ?? {}
  if (typeof code !== 'string' || typeof message !== 'string') {
    return new ApiError(
      response.status,
      'SERVER_ERROR',
      'Something went wrong. Please try again.',
    )
  }
  // The backend writes these as "password: Use at least 8 characters".
  const match = code === 'INVALID_INPUT' && /^([\w.]+): (.+)$/s.exec(message)
  return match
    ? new ApiError(response.status, code, match[2], match[1])
    : new ApiError(response.status, code, message)
}

export const api = {
  get: <T>(path: string, options?: Options) =>
    request<T>('GET', path, undefined, options),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, body),
  delete: (path: string) => request<void>('DELETE', path),
}
