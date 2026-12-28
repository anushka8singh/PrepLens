import { Button } from './Button'
import { StatusMessage } from './StatusMessage'

type Props = { message: string; onRetry: () => void }

/** Shown when data for a page could not be loaded. */
export function LoadError({ message, onRetry }: Props) {
  return (
    <div className="flex flex-col items-start gap-4">
      <StatusMessage tone="error">{message}</StatusMessage>
      <Button variant="secondary" onClick={onRetry}>
        Try again
      </Button>
    </div>
  )
}
