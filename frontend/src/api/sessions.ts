import { api } from './client'

export type SessionStatus =
  | 'generating'
  | 'ready'
  | 'in_progress'
  | 'grading'
  | 'completed'
  | 'failed'

export type Session = {
  id: string
  type: 'resume' | 'project'
  status: SessionStatus
  question_count: number
  answered: number
  score: number | null
  created_at: string
  error: string | null
}

export type TopicStats = {
  topic: string
  score: number
  question_count: number
  weak: boolean
}

export const listSessions = (signal?: AbortSignal) =>
  api.get<Session[]>('/sessions', { signal })

export const getTopicStats = (signal?: AbortSignal) =>
  api.get<TopicStats[]>('/stats/topics', { signal })
