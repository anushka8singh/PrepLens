import type { UseQueryResult } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'

import { AnswerSheet } from './AnswerSheet'
import { DeletedMessage, type Deleted } from './DeletedMessage'
import { LoadError } from './LoadError'
import { SavedList, type SavedItem, type SavedKind } from './SavedList'

type Props<T> = {
  query: UseQueryResult<T[]>
  toItem: (saved: T) => SavedItem
  kind: SavedKind
  /** The page title with saved items, and without. */
  titles: { choose: string; add: string }
  listTitle: string
  /** The form for a new one. It has the main heading when nothing is saved. */
  form: (Heading: 'h1' | 'h2') => ReactNode
}

/** Pick something saved or add a new one. Without saved ones there is only the form. */
export function SavedPage<T>({ query, toItem, kind, titles, listTitle, form }: Props<T>) {
  const [deleted, setDeleted] = useState<Deleted>()
  const saved = query.data ?? []
  const hasSaved = saved.length > 0

  if (query.isPending) {
    return (
      <p role="status" className="text-muted">
        Loading...
      </p>
    )
  }
  return (
    <div className="flex flex-col gap-6">
      <title>{`${hasSaved ? titles.choose : titles.add} | PrepLens`}</title>
      {hasSaved && <h1 className="text-4xl font-bold">{titles.choose}</h1>}
      <DeletedMessage deleted={deleted} />
      {/* The form below still works. */}
      {query.error && !query.data && (
        <LoadError message={query.error.message} onRetry={query.refetch} />
      )}
      <div className="grid items-start gap-6 lg:grid-cols-2 lg:gap-8">
        {hasSaved && (
          <SavedList
            title={listTitle}
            items={saved.map(toItem)}
            kind={kind}
            onDeleted={(name) => setDeleted({ name })}
          />
        )}
        {form(hasSaved ? 'h2' : 'h1')}
        {!hasSaved && (
          // Only a picture of what comes at the end.
          <div
            aria-hidden="true"
            className="hidden place-items-center self-stretch rounded-card bg-accent p-12 lg:grid"
          >
            <AnswerSheet />
          </div>
        )}
      </div>
    </div>
  )
}
