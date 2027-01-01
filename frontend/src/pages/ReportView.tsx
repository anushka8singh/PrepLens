import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, type ReactNode } from 'react'
import { useNavigate } from 'react-router'

import { disputeAnswer, type QuestionReport, type Report } from '../api/report'
import { practiseWeakTopics } from '../api/sessions'
import { Button, ButtonLink } from '../components/Button'
import { Card } from '../components/Card'
import { CodeBlock } from '../components/CodeBlock'
import { MarkedAnswer } from '../components/MarkedAnswer'
import { PointList } from '../components/PointList'
import { ScoreBar } from '../components/ScoreBar'
import { ScoreLens } from '../components/ScoreLens'
import { StatusMessage } from '../components/StatusMessage'
import { formatDate, formatScore } from '../format'
import { topicName } from '../topics'

export function ReportView({ report }: { report: Report }) {
  const topics = Object.entries(report.topic_scores).sort((a, b) => a[1] - b[1])

  return (
    <div className="flex flex-col gap-10">
      <div className="grid overflow-hidden rounded-card shadow-sheet lg:grid-cols-[1fr_1.15fr]">
        <div className="on-dark bg-accent p-6 text-white sm:p-10">
          <div className="flex flex-wrap items-center gap-x-10 gap-y-6">
            <ScoreLens score={report.score} handle className="text-5xl" />
            <div>
              <h2 className="text-2xl font-bold">Overall score</h2>
              <p className="mt-1 text-white/85">
                {report.type === 'resume' ? 'Resume interview' : 'Project interview'},{' '}
                {formatDate(report.submitted_at)}
              </p>
            </div>
          </div>
          <h2 className="mt-9 text-xl font-bold">Weak topics</h2>
          <p className="mt-1 text-lg text-white/90">
            {report.weak_topics.length > 0
              ? report.weak_topics.map(topicName).join(', ')
              : 'None. Every topic is at 50% or more.'}
          </p>
          {report.weak_topics.length > 0 && <PractiseButton sessionId={report.id} />}
        </div>
        <div className="bg-surface p-6 sm:p-10">
          <h2 className="text-2xl font-bold">Topic scores</h2>
          <ul className="mt-6 flex flex-col gap-6">
            {topics.map(([topic, score]) => (
              <li key={topic}>
                <div className="flex items-baseline justify-between gap-4 text-lg">
                  <span className="font-semibold">
                    {topicName(topic)}
                    {report.weak_topics.includes(topic) && (
                      <span className="font-normal text-danger"> (weak)</span>
                    )}
                  </span>
                  <span className="font-bold tabular-nums">{formatScore(score)}</span>
                </div>
                <ScoreBar score={score} />
              </li>
            ))}
          </ul>
        </div>
      </div>

      <section aria-labelledby="questions" className="flex flex-col gap-5">
        <div>
          <h2 id="questions" className="text-3xl font-bold">
            Your answers
          </h2>
          <p className="mt-2 text-muted">
            <span className="marker text-ink">Marked words</span> earned a full point.{' '}
            <span className="marker-partial text-ink">Dotted words</span> earned half a point.
          </p>
        </div>
        {report.questions.map((question) => (
          <QuestionCard key={question.answer_id} item={question} sessionId={report.id} />
        ))}
      </section>

      <div className="flex flex-wrap gap-3">
        <ButtonLink to={`/new/${report.type}`}>Practise again</ButtonLink>
        <ButtonLink to="/dashboard" variant="secondary">
          Back to the dashboard
        </ButtonLink>
      </div>
    </div>
  )
}

function PractiseButton({ sessionId }: { sessionId: string }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const practise = useMutation({
    mutationFn: () => practiseWeakTopics(sessionId),
    onSuccess: () => client.invalidateQueries({ queryKey: ['sessions'] }),
  })

  return (
    <div className="mt-5 flex flex-col items-start gap-3">
      {practise.error && <StatusMessage tone="error">{practise.error.message}</StatusMessage>}
      <Button
        variant="marker"
        disabled={practise.isPending}
        onClick={() =>
          practise.mutate(undefined, { onSuccess: ({ id }) => navigate(`/interview/${id}`) })
        }
      >
        {practise.isPending ? 'Starting...' : 'Practise weak topics'}
      </Button>
      <p className="text-white/85">4 new questions on your weakest topics.</p>
    </div>
  )
}

function QuestionCard({ item, sessionId }: { item: QuestionReport; sessionId: string }) {
  const answered = item.answer.trim() !== ''

  return (
    <Card>
      <article aria-labelledby={item.answer_id} className="flex flex-col gap-7">
        <div className="flex items-start justify-between gap-5">
          <div className="min-w-0">
            <p className="text-muted">
              Question {item.position}, {topicName(item.topic)}
            </p>
            <h3
              id={item.answer_id}
              className="mt-1.5 max-w-3xl text-2xl leading-snug font-bold break-words whitespace-pre-line"
            >
              {item.text}
            </h3>
            {item.source.line && (
              <p className="mt-2 break-words text-muted">From your resume: {item.source.line}</p>
            )}
          </div>
          <ScoreLens score={item.score} className="text-lg sm:text-xl" />
        </div>
        <CodeBlock {...item.source} />

        <div className="grid gap-x-12 gap-y-7 lg:grid-cols-[1.15fr_1fr]">
          <Part title="Your answer">
            {answered ? (
              <p className="text-lg leading-loose break-words whitespace-pre-line">
                <MarkedAnswer answer={item.answer} points={item.points} />
              </p>
            ) : (
              <p className="text-muted">You did not answer this question.</p>
            )}
          </Part>
          <Part title="What a good answer covers">
            <PointList points={item.points} />
          </Part>
          {answered && (
            <Part title="Feedback">
              <p className="break-words">{item.feedback}</p>
            </Part>
          )}
          <Part title="Sample answer">
            <p className="break-words whitespace-pre-line">{item.sample_answer}</p>
          </Part>
        </div>
        {answered && <Dispute item={item} sessionId={sessionId} />}
      </article>
    </Card>
  )
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="max-w-prose min-w-0">
      <h4 className="mb-2 text-lg font-bold">{title}</h4>
      {children}
    </div>
  )
}

function Dispute({ item, sessionId }: { item: QuestionReport; sessionId: string }) {
  const client = useQueryClient()
  const thanks = useRef<HTMLParagraphElement>(null)
  const dispute = useMutation({
    mutationFn: () => disputeAnswer(item.answer_id),
    onSuccess: () =>
      client.setQueryData<Report>(
        ['report', sessionId],
        (old) =>
          old && {
            ...old,
            questions: old.questions.map((question) =>
              question.answer_id === item.answer_id ? { ...question, disputed: true } : question,
            ),
          },
      ),
  })

  // The pressed button is gone, so the keyboard and screen reader go to the reply.
  const justSent = item.disputed && dispute.isSuccess
  useEffect(() => {
    if (justSent) thanks.current?.focus()
  }, [justSent])

  if (item.disputed) {
    return (
      <p ref={thanks} tabIndex={-1} className="text-muted outline-none">
        You disagreed with this grading. Thank you, we use this to improve it. Your score
        stays the same.
      </p>
    )
  }
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-3 border-t border-line pt-5">
      {dispute.error && <StatusMessage tone="error">{dispute.error.message}</StatusMessage>}
      <Button
        variant="secondary"
        aria-label={`I disagree with the grading of question ${item.position}`}
        disabled={dispute.isPending}
        onClick={() => dispute.mutate()}
      >
        I disagree
      </Button>
      <p className="text-muted">Tell us if this grading looks wrong to you.</p>
    </div>
  )
}
