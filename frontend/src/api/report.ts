import { api } from './client'
import type { Session } from './sessions'

export type PointStatus = 'covered' | 'partial' | 'missing'

export type PointResult = {
  point: string
  status: PointStatus
  /** Words from the answer that show it. Empty for a missing point. */
  quote: string
}

export type QuestionReport = {
  position: number
  topic: string
  difficulty: 'easy' | 'medium' | 'hard'
  text: string
  /** `line` is from a resume. The rest is from a repo. */
  source: { line?: string; file?: string; start_line?: number; code?: string }
  answer_id: string
  answer: string
  score: number
  points: PointResult[]
  feedback: string
  sample_answer: string
  disputed: boolean
}

export type Report = {
  id: string
  type: Session['type']
  submitted_at: string
  score: number
  topic_scores: Record<string, number>
  weak_topics: string[]
  questions: QuestionReport[]
}

export const getReport = (sessionId: string, signal?: AbortSignal) =>
  api.get<Report>(`/sessions/${sessionId}/report`, { signal })

/** "I disagree": tells us the grading looks wrong. The score stays the same. */
export const disputeAnswer = (answerId: string) =>
  api.post<void>(`/answers/${answerId}/dispute`)
