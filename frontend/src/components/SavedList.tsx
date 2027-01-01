import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useId, useState } from 'react'

import { isMissing } from '../api/client'
import { formatDateTime } from '../format'
import { Button, ButtonLink } from './Button'
import { Card } from './Card'
import { StatusMessage } from './StatusMessage'

export type SavedItem = {
  id: string
  name: string
  created_at: string
  /** Shown before the date when the item is not ready. */
  note?: string
  open?: { to: string; label: string }
}

export type SavedKind = {
  /** The query keys of the whole list and of one item. */
  listKey: string
  itemKey: string
  /** Says what goes and what stays. */
  question: string
  remove: (id: string) => Promise<unknown>
}

type Props = {
  title: string
  items: SavedItem[]
  kind: SavedKind
  /** Gets the name of the item. */
  onDeleted: (name: string) => void
}

/** Things from before that can be used again or deleted. */
export function SavedList({ title, items, ...rest }: Props) {
  const id = useId()

  return (
    <Card>
      <h2 id={id} className="text-xl font-bold">
        {title}
      </h2>
      <ul aria-labelledby={id} className="mt-2 divide-y divide-line">
        {items.map((item) => (
          <Row key={item.id} item={item} {...rest} />
        ))}
      </ul>
    </Card>
  )
}

type RowProps = { item: SavedItem } & Pick<Props, 'kind' | 'onDeleted'>

function Row({ item, kind, onDeleted }: RowProps) {
  const { id, name, created_at, note, open } = item
  const client = useQueryClient()
  const [asking, setAsking] = useState(false)
  // After "Keep it" the keyboard goes back to the Delete button.
  const [kept, setKept] = useState(false)
  const remove = useMutation({
    mutationFn: async () => {
      try {
        await kind.remove(id)
      } catch (error) {
        // Already deleted in another tab, so there is nothing left to do.
        if (!isMissing(error)) throw error
      }
    },
    onSuccess: async () => {
      // An older list still on its way must not bring the row back.
      await client.cancelQueries({ queryKey: [kind.listKey] })
      onDeleted(name)
      client.setQueryData<{ id: string }[]>([kind.listKey], (old) =>
        old?.filter((other) => other.id !== id),
      )
      client.removeQueries({ queryKey: [kind.itemKey, id] })
    },
  })

  return (
    <li className="flex flex-col gap-3 py-4 last:pb-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="font-semibold wrap-anywhere">{name}</p>
          <p className="text-muted">
            {note && `${note} `}
            <time dateTime={created_at}>{formatDateTime(created_at)}</time>
          </p>
        </div>
        {!asking && (
          <div className="flex flex-wrap gap-2">
            {open && (
              <ButtonLink to={open.to} variant="secondary" aria-label={`${open.label}: ${name}`}>
                {open.label}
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
          <p id={`${id}-ask`}>{kind.question}</p>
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
