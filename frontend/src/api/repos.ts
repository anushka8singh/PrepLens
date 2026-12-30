import { api } from './client'

export type RepoSummary = { description: string; tech_stack: string[] }

export type RepoStatus = 'fetching' | 'chunking' | 'embedding' | 'ready' | 'failed'

export type Repo = {
  id: string
  status: RepoStatus
  owner: string
  name: string
  /** Parts of the code that are ready for search. Both are 0 before "embedding". */
  chunks_done: number
  chunks_total: number
  summary: RepoSummary | null
  error: string | null
}

type Started = { id: string; status: RepoStatus }

export const addRepo = (url: string) => api.post<Started>('/repos', { url })

export const getRepo = (id: string, signal?: AbortSignal) =>
  api.get<Repo>(`/repos/${id}`, { signal })

export const updateRepo = (id: string, changes: RepoSummary) =>
  api.patch<Repo>(`/repos/${id}`, changes)

export const retryRepo = (id: string) => api.post<Started>(`/repos/${id}/retry`)
