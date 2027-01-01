import { api } from './client'

export type RepoSummary = { description: string; tech_stack: string[] }

export type RepoStatus = 'fetching' | 'chunking' | 'embedding' | 'ready' | 'failed'

export type Repo = {
  id: string
  status: RepoStatus
  owner: string
  name: string
  created_at: string
  /** Parts of the code that are ready for search. Both are 0 before "embedding". */
  chunks_done: number
  chunks_total: number
  summary: RepoSummary | null
  error: string | null
}

/** One row of the list of saved projects. */
export type SavedRepo = Pick<Repo, 'id' | 'status' | 'owner' | 'name' | 'created_at'>

type Started = { id: string; status: RepoStatus }

export const addRepo = (url: string) => api.post<Started>('/repos', { url })

export const listRepos = (signal?: AbortSignal) => api.get<SavedRepo[]>('/repos', { signal })

export const deleteRepo = (id: string) => api.delete(`/repos/${id}`)

export const getRepo = (id: string, signal?: AbortSignal) =>
  api.get<Repo>(`/repos/${id}`, { signal })

export const updateRepo = (id: string, changes: RepoSummary) =>
  api.patch<Repo>(`/repos/${id}`, changes)

export const retryRepo = (id: string) => api.post<Started>(`/repos/${id}/retry`)
