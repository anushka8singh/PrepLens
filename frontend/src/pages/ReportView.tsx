import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, type ReactNode } from 'react'
import { useNavigate } from 'react-router'

import {
  disputeAnswer,
  type PointResult,
  type PointStatus,
  type QuestionReport,
  type Report,
} from '../api/report'
import { practiseWeakTopics } from '../api/sessions'
import { Button, ButtonLink } from '../components/Button'
import { Card } from '../components/Card'
import { CodeBlock } from '../components/CodeBlock'
import { StatusMessage } from '../components/StatusMessage'
import { formatDate, formatScore } from '../format'
import { topicName } from '../topics'

export function ReportView({ report }: { report: Report }) {
  const topics = Object.entries(report.topic_scores).sort((a, b) => a[1] - b[1])

  return (
    <div className="flex flex-col gap-10">
      <div className="grid items-start gap-5 lg:grid-cols-[1fr_1.6fr]">
        <Card>
          <h2 className="text-muted">Overall score</h2>
          <p className="mt-1 text-5xl font-semibold">{formatScore(report.score)}</p>
          <p className="mt-3 text-muted">
            {report.type === 'resume' ? 'Resume interview' : 'Project interview'},{' '}
            {formatDate(report.submitted_at)}
          </p>
          <h2 className="mt-5 font-semibold">Weak topics</h2>
          <p className="mt-1 text-muted">
            {report.weak_topics.length > 0
              ? report.weak_topics.map(topicName).join(', ')
              : 'None. Every topic is at 50% or more.'}
          </p>
          {report.weak_topics.length > 0 && <PractiseButton sessionId={report.id} />}
        </Card>
        <Card>
          <h2 className="text-xl font-semibold">Topic scores</h2>
          <ul className="mt-4 flex flex-col gap-4">
            {topics.map(([topic, score]) => (
              <li key={topic}>
                <div className="flex justify-between gap-4">
                  <span>
                    {topicName(topic)}
                    {report.weak_topics.includes(topic) && (
                      <span className="text-muted"> (weak)</span>
                    )}
                  </span>
                  <span className="font-semibold">{formatScore(score)}</span>
                </div>
                <div aria-hidden="true" className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line">
                  <div className="h-full bg-accent" style={{ width: `${score}%` }} />
                </div>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <section aria-labelledby="questions" className="flex flex-col gap-5">
        <h2 id="questions" className="text-xl font-semibold">
          Your answers
        </h2>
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
        disabled={practise.isPending}
        onClick={() =>
          practise.mutate(undefined, { onSuccess: ({ id }) => navigate(`/interview/${id}`) })
        }
      >
        {practise.isPending ? 'Starting...' : 'Practise weak topics'}
      </Button>
      <p className="text-muted">4 new questions on your weakest topics.</p>
    </div>
  )
}

function QuestionCard({ item, sessionId }: { item: QuestionReport; sessionId: string }) {
  const answered = item.answer.trim() !== ''

  return (
    <Card>
      <article aria-labelledby={item.answer_id} className="flex flex-col gap-6">
        <div>
          <p className="flex justify-between gap-4 text-muted">
            <span>
              Question {item.position}, {topicName(item.topic)}
            </span>
            <span className="font-semibold text-ink">{formatScore(item.score)}</span>
          </p>
          <h3
            id={item.answer_id}
            className="mt-2 text-lg font-semibold break-words whitespace-pre-line"
          >
            {item.text}
          </h3>
          {item.source.line && (
            <p className="mt-2 break-words text-muted">From your resume: {item.source.line}</p>
          )}
          <CodeBlock {...item.source} />
        </div>

        <Part title="Your answer">
          {answered ? (
            <p className="break-words whitespace-pre-line">{item.answer}</p>
          ) : (
            <p className="text-muted">You did not answer this question.</p>
          )}
        </Part>
        <Part title="What a good answer covers">
          <ul className="flex flex-col gap-3">
            {item.points.map((point) => (
              <Point key={point.point} result={point} />
            ))}
          </ul>
        </Part>
        {answered && (
          <Part title="Feedback">
            <p className="break-words">{item.feedback}</p>
          </Part>
        )}
        <Part title="Sample answer">
          <p className="break-words whitespace-pre-line">{item.sample_answer}</p>
        </Part>
        {answered && <Dispute item={item} sessionId={sessionId} />}
      </article>
    </Card>
  )
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="max-w-prose">
      <h4 className="mb-1.5 font-semibold">{title}</h4>
      {children}
    </div>
  )
}

// Each status has its own words and its own shape, so nobody needs the colours.
const statuses: Record<PointStatus, { text: string; look: string; icon: ReactNode }> = {
  covered: {
    text: 'Covered',
    look: 'text-success',
    icon: <path d="M7.5 12.5l3 3 6-6.5" />,
  },
  partial: {
    text: 'Partly covered',
    look: 'text-ink',
    icon: <path d="M7.5 12h9" />,
  },
  missing: {
    text: 'Missing',
    look: 'text-danger',
    icon: <path d="M8.5 8.5l7 7M15.5 8.5l-7 7" />,
  },
}

function Point({ result }: { result: PointResult }) {
  const { text, look, icon } = statuses[result.status]
  return (
    <li className="flex gap-3">
      <svg
        aria-hidden="true"
        viewBox="0 0 24 24"
        className={`size-6 shrink-0 ${look}`}
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <circle cx="12" cy="12" r="10" />
        {icon}
      </svg>
      <div className="min-w-0 break-words">
        <span className={`font-semibold ${look}`}>{text}:</span> {result.point}
        {result.quote && <p className="text-muted">You said: “{result.quote}”</p>}
      </div>
    </li>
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
    <div className="flex flex-col items-start gap-3">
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
