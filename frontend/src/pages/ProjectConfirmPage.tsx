import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router'

import { isMissing } from '../api/client'
import { updateRepo, type Repo, type RepoSummary } from '../api/repos'
import { createSession } from '../api/sessions'
import { Button } from '../components/Button'
import { Card } from '../components/Card'
import { CountPicker, DEFAULT_COUNT } from '../components/CountPicker'
import { Input, Textarea } from '../components/Input'
import { LoadError } from '../components/LoadError'
import { StatusMessage } from '../components/StatusMessage'
import { useRepo } from '../hooks/useRepo'
import { splitList } from './ConfirmForm'
import { ErrorPage } from './ErrorPage'

/** Shows what was found in the repo, so the user can correct it. */
export function ProjectConfirmPage() {
  const id = useParams().id!
  const { repo, error, refetch } = useRepo(id)

  if (isMissing(error)) {
    return <ErrorPage title="Project not found" message="Please add your project again." />
  }
  if (repo && repo.status !== 'ready') return <Navigate to={`/new/project?repo=${id}`} replace />

  return (
    <div className="flex flex-col gap-6">
      <title>Check your project | PrepLens</title>
      <h1 className="text-3xl font-bold">Check your project</h1>
      {repo ? (
        <ProjectForm key={id} repo={repo} />
      ) : error ? (
        <LoadError message={error.message} onRetry={refetch} />
      ) : (
        <p role="status" className="text-muted">
          Loading...
        </p>
      )}
    </div>
  )
}

function ProjectForm({ repo }: { repo: Repo }) {
  const found = repo.summary ?? { description: '', tech_stack: [] }
  const navigate = useNavigate()
  const client = useQueryClient()
  const [tech, setTech] = useState(found.tech_stack.join(', '))
  const [description, setDescription] = useState(found.description)
  const [count, setCount] = useState(DEFAULT_COUNT)

  const start = useMutation({
    mutationFn: async () => {
      const changes = { description: description.trim(), tech_stack: splitList(tech) }
      if (!sameContent(changes, found)) {
        client.setQueryData(['repo', repo.id], await updateRepo(repo.id, changes))
      }
      return createSession({ type: 'project', source_id: repo.id, question_count: count })
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ['sessions'] }),
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    if (start.isPending) return
    start.mutate(undefined, { onSuccess: ({ id }) => navigate(`/interview/${id}`) })
  }

  return (
    <form noValidate onSubmit={submit} className="grid items-start gap-6 lg:grid-cols-[1fr_24rem] lg:gap-8">
      <div className="flex min-w-0 flex-col gap-6">
        <p className="text-muted">
          We found this in{' '}
          <span className="break-words">
            {repo.owner}/{repo.name}
          </span>
          . Correct what is wrong, because it helps us write better questions.
        </p>
        <Card className="flex flex-col gap-5">
          <Input
            label="Technologies"
            hint="Separate them with commas."
            value={tech}
            onChange={(event) => setTech(event.target.value)}
          />
          <Textarea
            label="What the project does"
            hint={
              found.description
                ? undefined
                : 'We could not write this for you. One or two sentences are enough.'
            }
            value={description}
            onChange={(event) => setDescription(event.target.value)}
          />
        </Card>
      </div>
      <Card className="flex flex-col gap-6 lg:sticky lg:top-6">
        <CountPicker value={count} onChange={setCount} />
        {start.error && <StatusMessage tone="error">{start.error.message}</StatusMessage>}
        <Button type="submit" disabled={start.isPending}>
          {start.isPending ? 'Starting...' : 'Start interview'}
        </Button>
      </Card>
    </form>
  )
}

const sameContent = (a: RepoSummary, b: RepoSummary) =>
  a.description === b.description && a.tech_stack.join('\n') === b.tech_stack.join('\n')
