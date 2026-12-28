import { Textarea } from './Input'

export const MAX_ANSWER = 3000

export type SaveState = 'none' | 'unsaved' | 'saving' | 'saved' | 'failed'

const stateText: Record<SaveState, string> = {
  none: '',
  unsaved: 'Not saved yet',
  saving: 'Saving...',
  saved: 'Saved',
  failed: 'Failed to save',
}

type Props = {
  text: string
  state: SaveState
  /** While saving, so no new text is typed that would be left out. */
  locked: boolean
  onChange: (text: string) => void
}

/** Where the user answers. It only shows and reports text; saving happens outside. */
export function AnswerBox({ text, state, locked, onChange }: Props) {
  const length = countChars(text)
  const failed = state === 'failed'

  return (
    <div>
      <Textarea
        label="Your answer"
        rows={10}
        value={text}
        readOnly={locked}
        onChange={(event) => onChange(event.target.value)}
        hint={`${length} of ${MAX_ANSWER} characters`}
        error={
          length > MAX_ANSWER
            ? `Your answer is ${length - MAX_ANSWER} characters too long.`
            : undefined
        }
      />
      <p
        role="status"
        className={`mt-1 flex min-h-6 items-center gap-1.5 ${failed ? 'font-semibold text-danger' : 'text-muted'}`}
      >
        {state === 'saved' && (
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
            <path d="M5 12.5l4.5 4.5L19 7.5" />
          </svg>
        )}
        {stateText[state]}
      </p>
    </div>
  )
}

/** Counts like the backend: an emoji is one character, not two. */
export const countChars = (text: string) => [...text].length
