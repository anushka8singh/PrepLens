import type { SpeechLanguage, useSpeechToText } from '../hooks/useSpeechToText'
import { Button } from './Button'

export type Recorder = ReturnType<typeof useSpeechToText> & {
  language: SpeechLanguage
  setLanguage: (language: SpeechLanguage) => void
}

const statusText = {
  off: '',
  starting: 'Starting. Allow the microphone if your browser asks.',
  listening: 'Listening. Speak now, and press Stop when you are done.',
  stopping: 'Finishing the last words...',
}

/** The controls for speaking. The words go into the answer box below it. */
export function RecordPanel({ recorder, locked }: { recorder: Recorder; locked: boolean }) {
  const { status, interim, language, setLanguage, start, stop } = recorder
  const on = status !== 'off'

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1.5 font-semibold">
          Language
          <select
            value={language}
            disabled={on || locked}
            onChange={(event) => setLanguage(event.target.value as SpeechLanguage)}
            className="min-h-11 rounded-control border border-muted bg-surface px-3 font-normal disabled:opacity-60"
          >
            <option value="en-IN">English (India)</option>
            <option value="hi-IN">Hindi (हिन्दी)</option>
          </select>
        </label>
        {on ? (
          <Button onClick={stop} disabled={status === 'stopping'}>
            Stop
          </Button>
        ) : (
          <Button onClick={start} disabled={locked}>
            Start recording
          </Button>
        )}
      </div>
      <p role="status" className="flex items-center gap-3 font-semibold empty:hidden">
        {status === 'listening' && (
          <span aria-hidden="true" className="flex h-7 shrink-0 items-center gap-1">
            {[14, 26, 18, 28, 12].map((height, index) => (
              <span
                key={height}
                className="w-1 rounded-full bg-danger motion-safe:animate-voice"
                style={{ height, animationDelay: `${index * -0.23}s` }}
              />
            ))}
          </span>
        )}
        {statusText[status]}
      </p>
      {interim && <p className="break-words text-muted italic">{interim}</p>}
      <p className="text-muted">
        Your browser may send your voice to its own speech service, such as Google's in
        Chrome. We get only the text.
      </p>
    </div>
  )
}
