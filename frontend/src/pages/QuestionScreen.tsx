import { useEffect, useRef, useState } from 'react'

import { addSpeech, countChars, editByHand, MAX_ANSWER, NO_ANSWER } from '../answers'
import type { Answer, SeenQuestion } from '../api/questions'
import { AnswerBox, type AnswerMode, type SaveState } from '../components/AnswerBox'
import { Button } from '../components/Button'
import { Card } from '../components/Card'
import { CodeBlock } from '../components/CodeBlock'
import { ListenButton } from '../components/ListenButton'
import { LoadError } from '../components/LoadError'
import { Progress } from '../components/Progress'
import { StatusMessage } from '../components/StatusMessage'
import { readDraft, writeDraft } from '../drafts'
import { useInterview } from '../hooks/useInterview'
import { useSpeakQuestion } from '../hooks/useSpeakQuestion'
import { useSpeechToText, type SpeechLanguage } from '../hooks/useSpeechToText'
import { topicName } from '../topics'

type Interview = ReturnType<typeof useInterview>

export function QuestionScreen({ sessionId }: { sessionId: string }) {
  const interview = useInterview(sessionId)
  const { progress, position, current, move, submit } = interview
  // The first question opens with the page. Later ones need the focus moved.
  const [moved, setMoved] = useState(false)
  // Kept here, so the next question opens in the same way.
  const [mode, setMode] = useState<AnswerMode>('type')
  const [language, setLanguage] = useState<SpeechLanguage>('en-IN')

  const error = progress.error ?? current.error
  if (!current.data) {
    if (error) {
      const retry = () => (progress.data ? current.refetch() : progress.refetch())
      return <LoadError message={error.message} onRetry={retry} />
    }
    return (
      <p role="status" className="text-muted">
        Loading your question...
      </p>
    )
  }

  const empty = submit.data ?? []
  if (empty.length > 0) return <EmptyWarning interview={interview} empty={empty} />

  return (
    <QuestionView
      // A new question starts with its own draft and no old messages.
      key={current.data.question.id}
      item={current.data}
      isLast={position === progress.data!.total}
      focusQuestion={moved}
      busy={move.isPending || submit.isPending}
      error={move.error ?? submit.error}
      mode={mode}
      setMode={setMode}
      language={language}
      setLanguage={setLanguage}
      onMove={(answer, to) => {
        submit.reset()
        move.mutate({ from: current.data, answer, to }, { onSuccess: () => setMoved(true) })
      }}
      onSubmit={(answer) => {
        move.reset()
        const open = { questionId: current.data.question.id, answer }
        submit.mutate({ force: false, open })
      }}
    />
  )
}

type ViewProps = {
  item: SeenQuestion
  isLast: boolean
  focusQuestion: boolean
  busy: boolean
  error: Error | null
  mode: AnswerMode
  setMode: (mode: AnswerMode) => void
  language: SpeechLanguage
  setLanguage: (language: SpeechLanguage) => void
  onMove: (answer: Answer, to: number) => void
  onSubmit: (answer: Answer) => void
}

function QuestionView(props: ViewProps) {
  const { item, isLast, focusQuestion, busy, error, mode, setMode, language, setLanguage } = props
  const { position, total, question } = item
  const heading = useRef<HTMLHeadingElement>(null)
  const speech = useSpeakQuestion(question.text)
  const recorder = useSpeechToText(language, (words) => change(addSpeech(latest(), words)))

  const saved = item.answer ?? NO_ANSWER
  const [draft, setDraft] = useState(() => readDraft(question.id))
  // Two pieces of speech can arrive before the next render, so also keep the
  // newest draft here.
  const newest = useRef(draft)
  const latest = () => newest.current ?? saved

  function change(answer: Answer) {
    newest.current = answer
    setDraft(answer)
    writeDraft(question.id, answer.text === saved.text ? undefined : answer)
  }

  useEffect(() => {
    if (focusQuestion) heading.current?.focus()
  }, [focusQuestion])

  const { text } = draft ?? saved
  const changed = text !== saved.text
  const tooLong = countChars(text) > MAX_ANSWER

  let state: SaveState = 'none'
  if (busy) state = 'saving'
  else if (changed) state = error ? 'failed' : 'unsaved'
  else if (item.answer) state = 'saved'

  /** Silence and microphone off at once, not only after the answer is saved. */
  function leave(go: (answer: Answer) => void) {
    speech.stop()
    // The last words may still be unfinished. They belong to the answer too.
    const words = recorder.finish()
    if (words) change(addSpeech(latest(), words))
    if (countChars(latest().text) <= MAX_ANSWER) go(latest())
  }
  const move = (to: number) => leave((answer) => props.onMove(answer, to))
  const submit = () => leave(props.onSubmit)

  // The microphone must not hear the question, so only one of them is on.
  const listen = {
    ...speech,
    play: () => {
      recorder.stop()
      speech.play()
    },
  }
  const record = {
    ...recorder,
    language,
    setLanguage,
    start: () => {
      speech.stop()
      recorder.start()
    },
  }

  return (
    <div className="flex flex-col gap-6">
      <title>{`Question ${position} of ${total} | PrepLens`}</title>
      <Progress label="Question" value={position} max={total} />

      <div className="grid gap-5 lg:min-h-[30rem] lg:grid-cols-[1fr_1.1fr]">
        <div className="on-dark min-w-0 rounded-card bg-accent p-6 text-white sm:p-9">
          <p className="inline-block rounded-full bg-white/15 px-4 py-1.5 font-semibold">
            Topic: {topicName(question.topic)}
          </p>
          <h1
            ref={heading}
            tabIndex={-1}
            className="mt-6 text-2xl leading-snug font-bold break-words whitespace-pre-line outline-none sm:text-[2rem] sm:leading-tight"
          >
            {question.text}
          </h1>
          <ListenButton speech={listen} />
          <CodeBlock {...question} />
        </div>
        <Card className="min-w-0">
          <AnswerBox
            text={text}
            state={state}
            locked={busy}
            onChange={(value) => change(editByHand(latest(), value))}
            mode={mode}
            onMode={setMode}
            recorder={record}
          />
        </Card>
      </div>

      {error && !busy && (
        <StatusMessage tone="error">
          {changed && 'Your answer is not saved, but your text is still here. '}
          {error.message}
        </StatusMessage>
      )}
      {isLast && (
        <p className="text-muted sm:text-right">
          After you submit, you cannot change your answers.
        </p>
      )}
      <div className="flex justify-between gap-3">
        {position > 1 && (
          <Button
            variant="secondary"
            disabled={busy || tooLong}
            onClick={() => move(position - 1)}
          >
            Previous
          </Button>
        )}
        {isLast ? (
          <Button className="ml-auto" disabled={busy || tooLong} onClick={submit}>
            Submit
          </Button>
        ) : (
          <Button
            className="ml-auto"
            disabled={busy || tooLong}
            onClick={() => move(position + 1)}
          >
            Next
          </Button>
        )}
      </div>
    </div>
  )
}

function EmptyWarning({ interview, empty }: { interview: Interview; empty: number[] }) {
  const { current, move, submit } = interview
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => heading.current?.focus(), [])

  const list = new Intl.ListFormat('en').format(empty.map(String))
  const one = empty.length === 1

  /** Everything is saved by now, so this only opens the question. */
  function goBack() {
    const from = current.data!
    move.mutate(
      { from, answer: from.answer ?? NO_ANSWER, to: empty[0] },
      { onSuccess: () => submit.reset() },
    )
  }

  return (
    <Card className="max-w-xl">
      <title>Empty answers | PrepLens</title>
      <h1 ref={heading} tabIndex={-1} className="text-3xl font-bold outline-none">
        {one ? `Question ${list} has no answer` : `Questions ${list} have no answer`}
      </h1>
      <p className="mt-2 mb-6 text-muted">
        An empty answer scores 0. After you submit, you cannot change your answers.
      </p>
      {move.error && <StatusMessage tone="error">{move.error.message}</StatusMessage>}
      <div className="mt-4 flex flex-wrap gap-3">
        <Button onClick={goBack} disabled={move.isPending}>
          Go to question {empty[0]}
        </Button>
        <Button variant="secondary" onClick={() => submit.mutate({ force: true })}>
          Submit anyway
        </Button>
      </div>
    </Card>
  )
}
