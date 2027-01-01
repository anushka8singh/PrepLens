import { useEffect, useRef } from 'react'

import { countChars, MAX_ANSWER } from '../answers'
import type { SpeechProblem } from '../hooks/useSpeechToText'
import { Textarea } from './Input'
import { RecordPanel, type Recorder } from './RecordPanel'
import { StatusMessage } from './StatusMessage'

export type SaveState = 'none' | 'unsaved' | 'saving' | 'saved' | 'failed'
export type AnswerMode = 'type' | 'record'

const stateText: Record<SaveState, string> = {
  none: '',
  unsaved: 'Not saved yet',
  saving: 'Saving...',
  saved: 'Saved',
  failed: 'Failed to save',
}

const problemText: Record<SpeechProblem, string> = {
  denied:
    'The microphone is blocked. Type your answer, or allow the microphone in the settings of your browser.',
  'no-microphone': 'No microphone was found. You can type your answer.',
  'no-speech': 'We did not hear anything. Try again or type your answer.',
  network: 'The speech service could not be reached. Try again or type your answer.',
  failed: 'Recording did not work in this browser. You can type your answer.',
}

type Props = {
  text: string
  state: SaveState
  /** While saving, so no new text is added that would be left out. */
  locked: boolean
  onChange: (text: string) => void
  mode: AnswerMode
  onMode: (mode: AnswerMode) => void
  recorder: Recorder
}

/** Where the user answers. Typing and speaking fill the same box, which stays editable. */
export function AnswerBox({ text, state, locked, onChange, mode, onMode, recorder }: Props) {
  const { supported, problem, stop } = recorder
  const box = useRef<HTMLTextAreaElement>(null)
  const length = countChars(text)
  const failed = state === 'failed'

  // Without a microphone only typing is left, so go there.
  const mustType = problem === 'denied' || problem === 'no-microphone'
  useEffect(() => {
    if (!mustType) return
    onMode('type')
    box.current?.focus()
  }, [mustType, onMode])

  function choose(next: AnswerMode) {
    if (next === 'type') stop()
    onMode(next)
  }

  return (
    <div className="flex flex-col gap-4">
      {supported && (
        <div
          role="group"
          aria-label="How to answer"
          className="flex gap-1 self-start rounded-xl bg-accent-soft p-1.5"
        >
          {(['type', 'record'] as const).map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={mode === value}
              onClick={() => choose(value)}
              className="min-h-11 cursor-pointer rounded-lg px-6 font-semibold text-muted hover:text-ink aria-pressed:bg-accent aria-pressed:text-white"
            >
              {value === 'type' ? 'Type' : 'Record'}
            </button>
          ))}
        </div>
      )}
      {problem && <StatusMessage tone="error">{problemText[problem]}</StatusMessage>}
      {supported && mode === 'record' && <RecordPanel recorder={recorder} locked={locked} />}

      <div>
        <Textarea
          ref={box}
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
    </div>
  )
}
