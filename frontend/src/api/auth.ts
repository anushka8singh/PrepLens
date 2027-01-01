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

export type LoginData = { username: string; password: string }
export type SignupData = LoginData & { email: string }

export const login = (data: LoginData) => api.post<User>('/auth/login', data)
export const signup = (data: SignupData) => api.post<User>('/auth/signup', data)
export const logout = () => api.post<void>('/auth/logout')
export const deleteAccount = () => api.delete('/auth/me')
export const forgotPassword = (email: string) =>
  api.post<null>('/auth/forgot-password', { email })
export const resetPassword = (data: { token: string; password: string }) =>
  api.post<void>('/auth/reset-password', data)
