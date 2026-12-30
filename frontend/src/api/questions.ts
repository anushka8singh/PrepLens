import { api } from './client'

/** The code and its place are only there in a project interview. */
export type Question = {
  id: string
  topic: string
  text: string
  code: string | null
  file: string | null
  start_line: number | null
  end_line: number | null
}

export type Answer = { text: string; input_mode: 'typed' | 'voice' | 'mixed' }

/** The first question without a saved answer, or `done` when there is none left. */
export type NextQuestion =
  | { done: true; total: number }
  | { done: false; total: number; position: number; question: Question }

/** A question the user has opened before. */
export type SeenQuestion = {
  position: number
  total: number
  question: Question
  answer: Answer | null
}

export const getNext = (sessionId: string, signal?: AbortSignal) =>
  api.get<NextQuestion>(`/sessions/${sessionId}/next`, { signal })

export const getQuestion = (sessionId: string, position: number, signal?: AbortSignal) =>
  api.get<SeenQuestion>(`/sessions/${sessionId}/questions/${position}`, { signal })

export const saveAnswer = (sessionId: string, questionId: string, answer: Answer) =>
  api.put<Answer>(`/sessions/${sessionId}/answers/${questionId}`, answer)

export const submitSession = (sessionId: string) =>
  api.post<{ id: string }>(`/sessions/${sessionId}/submit`)
