import { api, ApiError } from './client'

export type User = { id: string; username: string; email: string }

/** The logged-in user, or null. Not being logged in is a normal answer, not an error. */
export async function getCurrentUser(signal?: AbortSignal): Promise<User | null> {
  try {
    return await api.get<User>('/auth/me', { signal })
  } catch (error) {
    if (error instanceof ApiError && error.code === 'NOT_LOGGED_IN') return null
    throw error
  }
}
