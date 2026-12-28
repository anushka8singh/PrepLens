import type { ReactNode } from 'react'

import { Button } from './Button'
import { StatusMessage } from './StatusMessage'

type Props = {
  message: string
  busy: boolean
  /** Why the last retry could not start, if it could not. */
  retryError?: string
  onRetry: () => void
  /** Another way out, such as a link to a new upload. */
  children: ReactNode
}

/** Slow work on the server has failed and can be started again. */
export function WorkFailed({ message, busy, retryError, onRetry, children }: Props) {
  return (
    <div className="flex max-w-xl flex-col gap-4">
      <StatusMessage tone="error">{message}</StatusMessage>
      {retryError && <StatusMessage tone="error">{retryError}</StatusMessage>}
      <div className="flex flex-wrap gap-3">
        <Button onClick={onRetry} disabled={busy}>
          {busy ? 'Starting...' : 'Try again'}
        </Button>
        {children}
      </div>
    </div>
  )
}
