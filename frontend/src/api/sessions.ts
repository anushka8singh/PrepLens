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
  /** The file name of the resume or owner/name of the repo. Null when it was deleted. */
  source_name: string | null
  /** A short interview on the weak topics of an earlier one. */
  practice: boolean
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

export const getSession = (id: string, signal?: AbortSignal) =>
  api.get<Session>(`/sessions/${id}`, { signal })

export const deleteSession = (id: string) => api.delete(`/sessions/${id}`)

export const createSession = (data: {
  type: Session['type']
  source_id: string
  question_count: number
}) => api.post<{ id: string; status: SessionStatus }>('/sessions', data)

/** Starts a new interview on the weak topics of this finished one. */
export const practiseWeakTopics = (id: string) =>
  api.post<{ id: string; status: SessionStatus }>(`/sessions/${id}/practice`)

export const retrySession = (id: string) =>
  api.post<{ id: string; status: SessionStatus }>(`/sessions/${id}/retry`)

/** What the interview was about, for lists. */
export const sourceName = ({ type, source_name }: Session) =>
  source_name ?? (type === 'resume' ? 'Deleted resume' : 'Deleted project')

/** The server is making questions or grading, so ask again soon. */
export const isWorking = ({ status }: Session) =>
  status === 'generating' || status === 'grading'

/** Everything after a submit is on the report page, everything before it on the interview page. */
export const isSubmitted = ({ status, answered, question_count }: Session) =>
  status === 'grading' ||
  status === 'completed' ||
  // A submit saves an answer for every question, so this one failed in grading.
  (status === 'failed' && answered === question_count)

export const getTopicStats = (signal?: AbortSignal) =>
  api.get<TopicStats[]>('/stats/topics', { signal })
