import { useEffect, useRef, useState } from 'react'

import type { SeenQuestion } from '../api/questions'
import { AnswerBox, countChars, MAX_ANSWER, type SaveState } from '../components/AnswerBox'
import { Button } from '../components/Button'
import { Card } from '../components/Card'
import { ListenButton } from '../components/ListenButton'
import { LoadError } from '../components/LoadError'
import { Progress } from '../components/Progress'
import { StatusMessage } from '../components/StatusMessage'
import { readDraft, writeDraft } from '../drafts'
import { useInterview } from '../hooks/useInterview'
import { useSpeakQuestion } from '../hooks/useSpeakQuestion'
import { topicName } from '../topics'

type Interview = ReturnType<typeof useInterview>

export function QuestionScreen({ sessionId }: { sessionId: string }) {
  const interview = useInterview(sessionId)
  const { progress, position, current, move, submit } = interview
  // The first question opens with the page. Later ones need the focus moved.
  const [moved, setMoved] = useState(false)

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
      onMove={(text, to) => {
        submit.reset()
        move.mutate({ from: current.data, text, to }, { onSuccess: () => setMoved(true) })
      }}
      onSubmit={() => {
        move.reset()
        submit.mutate({ force: false })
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
  onMove: (text: string, to: number) => void
  onSubmit: () => void
}

function QuestionView({ item, isLast, focusQuestion, busy, error, onMove, onSubmit }: ViewProps) {
  const { position, total, question, answer } = item
  const heading = useRef<HTMLHeadingElement>(null)
  const speech = useSpeakQuestion(question.text)
  const [draft, setDraft] = useState(() => readDraft(question.id))

  useEffect(() => {
    if (focusQuestion) heading.current?.focus()
  }, [focusQuestion])

  const saved = answer?.text ?? ''
  const text = draft ?? saved
  const changed = text !== saved
  const tooLong = countChars(text) > MAX_ANSWER

  let state: SaveState = 'none'
  if (busy) state = 'saving'
  else if (changed) state = error ? 'failed' : 'unsaved'
  else if (answer) state = 'saved'

  // Silence at once, not only after the answer is saved.
  function move(to: number) {
    speech.stop()
    onMove(text, to)
  }
  function submit() {
    speech.stop()
    onSubmit()
  }

  function type(value: string) {
    setDraft(value)
    writeDraft(question.id, value === saved ? undefined : value)
  }

  return (
    <div className="flex flex-col gap-6">
      <title>{`Question ${position} of ${total} | PrepLens`}</title>
      <Progress label="Question" value={position} max={total} />

      <div className="grid items-start gap-5 lg:grid-cols-[1fr_1.2fr]">
        <Card>
          <p className="text-muted">Topic: {topicName(question.topic)}</p>
          <h1
            ref={heading}
            tabIndex={-1}
            className="mt-3 text-xl leading-normal font-semibold break-words whitespace-pre-line outline-none sm:text-2xl sm:leading-normal"
          >
            {question.text}
          </h1>
          <ListenButton speech={speech} />
        </Card>
        <Card>
          <AnswerBox text={text} state={state} locked={busy} onChange={type} />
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
      { from, text: from.answer?.text ?? '', to: empty[0] },
      { onSuccess: () => submit.reset() },
    )
  }

  return (
    <Card className="max-w-xl">
      <title>Empty answers | PrepLens</title>
      <h1 ref={heading} tabIndex={-1} className="text-2xl font-semibold outline-none">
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
