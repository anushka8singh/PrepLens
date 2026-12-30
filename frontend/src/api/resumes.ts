import { api } from './client'

export type Project = { name: string; description: string; tech_stack: string[] }

export type ParsedResume = {
  skills: string[]
  projects: Project[]
  experience: { company: string; role: string; duration: string; highlights: string[] }[]
  education: { institution: string; degree: string; duration: string; score: string }[]
}

export type ResumeStatus = 'processing' | 'ready' | 'failed'

export type Resume = {
  id: string
  status: ResumeStatus
  file_name: string
  created_at: string
  parsed: ParsedResume | null
  error: string | null
}

/** One row of the list of saved resumes. */
export type SavedResume = Pick<Resume, 'id' | 'status' | 'file_name' | 'created_at'>

type Started = { id: string; status: ResumeStatus }

export function uploadResume(file: File) {
  const form = new FormData()
  form.append('file', file)
  return api.post<Started>('/resumes', form)
}

export const listResumes = (signal?: AbortSignal) =>
  api.get<SavedResume[]>('/resumes', { signal })

export const deleteResume = (id: string) => api.delete(`/resumes/${id}`)

export const getResume = (id: string, signal?: AbortSignal) =>
  api.get<Resume>(`/resumes/${id}`, { signal })

export const updateResume = (
  id: string,
  changes: Pick<ParsedResume, 'skills' | 'projects'>,
) => api.patch<Resume>(`/resumes/${id}`, changes)

export const retryResume = (id: string) => api.post<Started>(`/resumes/${id}/retry`)
