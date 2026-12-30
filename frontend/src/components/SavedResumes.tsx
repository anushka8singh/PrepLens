import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useId, useState } from 'react'

import { isMissing } from '../api/client'
import { deleteResume, type SavedResume } from '../api/resumes'
import { formatDateTime } from '../format'
import { Button, ButtonLink } from './Button'
import { Card } from './Card'
import { StatusMessage } from './StatusMessage'

type Props = {
  resumes: SavedResume[]
  /** Gets the file name. */
  onDeleted: (name: string) => void
}

export function SavedResumes({ resumes, onDeleted }: Props) {
  const id = useId()

  return (
    <Card>
      <h2 id={id} className="text-xl font-semibold">
        Your saved resumes
      </h2>
      <ul aria-labelledby={id} className="mt-2 divide-y divide-line">
        {resumes.map((resume) => (
          <Row key={resume.id} resume={resume} onDeleted={onDeleted} />
        ))}
      </ul>
    </Card>
  )
}

const notes = { ready: '', processing: 'Still reading... ', failed: 'Could not be read. ' }

function Row({ resume, onDeleted }: { resume: SavedResume; onDeleted: Props['onDeleted'] }) {
  const { id, status, file_name: name, created_at } = resume
  const client = useQueryClient()
  const [asking, setAsking] = useState(false)
  // After "Keep it" the keyboard goes back to the Delete button.
  const [kept, setKept] = useState(false)
  const remove = useMutation({
    mutationFn: async () => {
      try {
        await deleteResume(id)
      } catch (error) {
        // Already deleted in another tab, so there is nothing left to do.
        if (!isMissing(error)) throw error
      }
    },
    onSuccess: async () => {
      // An older list still on its way must not bring the row back.
      await client.cancelQueries({ queryKey: ['resumes'] })
      onDeleted(name)
      client.setQueryData<SavedResume[]>(['resumes'], (old) => old?.filter((r) => r.id !== id))
      client.removeQueries({ queryKey: ['resume', id] })
    },
  })

  return (
    <li className="flex flex-col gap-3 py-4 last:pb-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="font-semibold wrap-anywhere">{name}</p>
          <p className="text-muted">
            {notes[status]}
            <time dateTime={created_at}>{formatDateTime(created_at)}</time>
          </p>
        </div>
        {!asking && (
          <div className="flex flex-wrap gap-2">
            {status !== 'processing' && (
              <ButtonLink
                to={`/new/resume/${id}/confirm`}
                variant="secondary"
                aria-label={`${status === 'ready' ? 'Use this resume' : 'Try again'}: ${name}`}
              >
                {status === 'ready' ? 'Use this resume' : 'Try again'}
              </ButtonLink>
            )}
            <Button
              variant="quiet"
              autoFocus={kept}
              aria-label={`Delete ${name}`}
              onClick={() => setAsking(true)}
            >
              Delete
            </Button>
          </div>
        )}
      </div>
      {asking && (
        <div role="group" aria-labelledby={`${id}-ask`} className="flex flex-col gap-3">
          <p id={`${id}-ask`}>Delete this resume? Your past interviews and reports stay.</p>
          {remove.error && <StatusMessage tone="error">{remove.error.message}</StatusMessage>}
          <div className="flex flex-wrap gap-2">
            <Button disabled={remove.isPending} onClick={() => remove.mutate()}>
              {remove.isPending ? 'Deleting...' : 'Delete'}
            </Button>
            <Button
              variant="secondary"
              autoFocus
              disabled={remove.isPending}
              onClick={() => {
                remove.reset()
                setKept(true)
                setAsking(false)
              }}
            >
              Keep it
            </Button>
          </div>
        </div>
      )}
    </li>
  )
}
