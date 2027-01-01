import { useEffect, useRef } from 'react'

import { StatusMessage } from './StatusMessage'

/** A new object for every deleted item, because two can have the same name. */
export type Deleted = { name: string }

/** The pressed button is gone, so the keyboard and screen reader come here. */
export function DeletedMessage({ deleted }: { deleted: Deleted | undefined }) {
  const message = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (deleted) message.current?.focus()
  }, [deleted])

  if (!deleted) return null
  return (
    <div ref={message} tabIndex={-1} className="break-words outline-none">
      <StatusMessage tone="success">{deleted.name} was deleted.</StatusMessage>
    </div>
  )
}
