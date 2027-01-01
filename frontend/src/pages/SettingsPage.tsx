import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'

import { listRepos } from '../api/repos'
import { listResumes } from '../api/resumes'
import { deleteSession, listSessions, sourceName, type Session } from '../api/sessions'
import { Button } from '../components/Button'
import { Card } from '../components/Card'
import { DeletedMessage, type Deleted } from '../components/DeletedMessage'
import { Input } from '../components/Input'
import { LoadError } from '../components/LoadError'
import { SavedList, type SavedItem, type SavedKind } from '../components/SavedList'
import { StatusMessage } from '../components/StatusMessage'
import { formatDate, formatScore } from '../format'
import { useDeleteAccount } from '../hooks/useAuthActions'
import { useCurrentUser } from '../hooks/useCurrentUser'
import { useFocusInvalid } from '../hooks/useFocusInvalid'
import { kind as repoKind, toItem as toRepoItem } from './ProjectPage'
import { kind as resumeKind, toItem as toResumeItem } from './UploadPage'

const sessionKind: SavedKind = {
  listKey: 'sessions',
  itemKey: 'session',
  question: 'Delete this interview with its questions, answers and report?',
  remove: deleteSession,
}

function toSessionItem(session: Session): SavedItem {
  const { id, type, practice, status, score, created_at } = session
  const result = status === 'completed' ? `Score ${formatScore(score ?? 0)}.` : 'Not finished.'
  const interview = type === 'resume' ? 'Resume interview' : 'Project interview'
  return {
    id,
    // With the date, because many have the same name.
    name: `${practice ? 'Practice' : interview} of ${formatDate(created_at)}`,
    created_at,
    note: `${sourceName(session)}. ${result}`,
  }
}

/** Only for deleting here, so without the buttons that start something. */
const withoutOpen = (item: SavedItem): SavedItem => ({ ...item, open: undefined })

export function SettingsPage() {
  const { data: user } = useCurrentUser()
  const resumes = useQuery({
    queryKey: ['resumes'],
    queryFn: ({ signal }) => listResumes(signal),
  })
  const repos = useQuery({ queryKey: ['repos'], queryFn: ({ signal }) => listRepos(signal) })
  const sessions = useQuery({
    queryKey: ['sessions'],
    queryFn: ({ signal }) => listSessions(signal),
  })

  return (
    <div className="flex flex-col gap-6">
      <title>Settings | PrepLens</title>
      <div>
        <h1 className="text-3xl font-bold">Settings</h1>
        {user && (
          <p className="mt-2 text-muted wrap-anywhere">
            You are logged in as {user.username} ({user.email}).
          </p>
        )}
      </div>
      <div className="grid items-start gap-6 lg:grid-cols-2 lg:gap-8">
        <DataList title="Resumes" query={resumes} toItem={toResumeItem} kind={resumeKind} />
        <DataList title="Projects" query={repos} toItem={toRepoItem} kind={repoKind} />
        <DataList title="Interviews" query={sessions} toItem={toSessionItem} kind={sessionKind} />
        {user && <DeleteAccount username={user.username} />}
      </div>
    </div>
  )
}

type DataListProps<T> = {
  title: string
  query: UseQueryResult<T[]>
  toItem: (saved: T) => SavedItem
  kind: SavedKind
}

function DataList<T>({ title, query, toItem, kind }: DataListProps<T>) {
  const [deleted, setDeleted] = useState<Deleted>()

  if (query.data?.length) {
    return (
      <div className="flex flex-col gap-3">
        <DeletedMessage deleted={deleted} />
        <SavedList
          title={title}
          items={query.data.map((saved) => withoutOpen(toItem(saved)))}
          kind={kind}
          onDeleted={(name) => setDeleted({ name })}
        />
      </div>
    )
  }
  return (
    <div className="flex flex-col gap-3">
      <DeletedMessage deleted={deleted} />
      <Card>
        <h2 className="mb-2 text-xl font-bold">{title}</h2>
        {query.data ? (
          <p className="text-muted">Nothing saved.</p>
        ) : query.error ? (
          <LoadError message={query.error.message} onRetry={query.refetch} />
        ) : (
          <p role="status" className="text-muted">
            Loading...
          </p>
        )}
      </Card>
    </div>
  )
}

function DeleteAccount({ username }: { username: string }) {
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState<{ text?: string }>({})
  const form = useRef<HTMLFormElement>(null)
  const remove = useDeleteAccount()
  useFocusInvalid(form, error)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (remove.isPending) return
    const typed = String(new FormData(event.currentTarget).get('confirm'))
    const isRight = typed.trim().toLowerCase() === username
    setError(isRight ? {} : { text: `Type ${username} to delete your account.` })
    if (isRight) remove.mutate()
  }

  return (
    <Card>
      <h2 className="text-xl font-bold">Delete account</h2>
      <p className="mt-2 text-muted">
        This deletes your account with all resumes, projects, interviews and reports. It cannot
        be undone.
      </p>
      {asking ? (
        <form ref={form} noValidate onSubmit={submit} className="mt-5 flex flex-col gap-4">
          <Input
            label="Your username, to confirm"
            name="confirm"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus
            disabled={remove.isPending}
            error={error.text}
          />
          {remove.error && <StatusMessage tone="error">{remove.error.message}</StatusMessage>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variant="danger" disabled={remove.isPending}>
              {remove.isPending ? 'Deleting...' : 'Delete everything'}
            </Button>
            <Button
              variant="secondary"
              disabled={remove.isPending}
              onClick={() => {
                remove.reset()
                setError({})
                setAsking(false)
              }}
            >
              Keep my account
            </Button>
          </div>
        </form>
      ) : (
        <Button variant="danger" className="mt-5" onClick={() => setAsking(true)}>
          Delete my account
        </Button>
      )}
    </Card>
  )
}
