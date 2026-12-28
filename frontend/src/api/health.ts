import { api } from './client'

export type Health = { status: string }

export const getHealth = () => api.get<Health>('/health')
