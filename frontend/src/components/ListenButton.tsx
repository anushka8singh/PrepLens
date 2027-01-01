import type { useSpeakQuestion } from '../hooks/useSpeakQuestion'
import { Button } from './Button'

/** Shows nothing when the browser cannot speak. */
export function ListenButton({ speech }: { speech: ReturnType<typeof useSpeakQuestion> }) {
  const { supported, speaking, failed, play, stop } = speech
  if (!supported) return null

  return (
    <div className="mt-6">
      <Button variant="secondary" onClick={speaking ? stop : play}>
        <svg
          aria-hidden="true"
          viewBox="0 0 24 24"
          className="size-5"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          {speaking ? (
            <rect x="6" y="6" width="12" height="12" rx="1" />
          ) : (
            <path d="M4 9v6h4l5 4V5L8 9zM16.5 8.5a5 5 0 0 1 0 7" />
          )}
        </svg>
        {speaking ? 'Stop' : 'Listen'}
      </Button>
      {failed && (
        <p role="alert" className="mt-2 font-semibold">
          Your browser could not read this aloud.
        </p>
      )}
    </div>
  )
}
