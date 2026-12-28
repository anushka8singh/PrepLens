import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import {
  getTopicStats,
  listSessions,
  type Session,
  type TopicStats,
} from '../api/sessions'
import { ButtonLink } from '../components/Button'
import { Card } from '../components/Card'
import { HowItWorks } from '../components/HowItWorks'
import { LoadError } from '../components/LoadError'
import { topicName } from '../topics'

const POLL_MS = 2000

const isWorking = ({ status }: Session) => status === 'generating' || status === 'grading'

export function DashboardPage() {
  const sessions = useQuery({
    queryKey: ['sessions'],
    queryFn: ({ signal }) => listSessions(signal),
    // Keep asking only while the server is making questions or grading.
    refetchInterval: ({ state }) => (state.data?.some(isWorking) ? POLL_MS : false),
  })
  const finished = sessions.data?.filter(({ status }) => status === 'completed').length ?? 0
  const topics = useQuery({
    // The number is in the key, so a newly finished interview loads new scores.
    queryKey: ['topic-stats', finished],
    queryFn: ({ signal }) => getTopicStats(signal),
    enabled: finished > 0,
  })

  return (
    <div className="flex flex-col gap-10">
      <title>Dashboard | PrepLens</title>

      <section aria-labelledby="start">
        <h1 id="start" className="mb-5 text-2xl font-semibold">
          Start an interview
        </h1>
        <div className="grid gap-5 sm:grid-cols-2">
          <ModeCard title="Resume Interview" text="Questions from your skills and projects.">
            <ButtonLink to="/new/resume">Start</ButtonLink>
          </ModeCard>
          <ModeCard title="Project Interview" text="Questions from a public GitHub repo.">
            <p className="flex min-h-11 items-center font-semibold text-muted">Coming soon</p>
          </ModeCard>
        </div>
      </section>

      {sessions.isPending ? (
        <p role="status" className="text-muted">
          Loading your interviews...
        </p>
      ) : !sessions.data ? (
        <LoadError message={sessions.error!.message} onRetry={sessions.refetch} />
      ) : sessions.data.length === 0 ? (
        <Section title="Your first interview">
          <Card>
            <p className="mb-5 text-muted">
              You have no interviews yet. Your scores and weak topics will show up here.
            </p>
            <HowItWorks />
          </Card>
        </Section>
      ) : (
        <div className="grid items-start gap-10 lg:grid-cols-[1.6fr_1fr]">
          <Section title="Past interviews">
            <Card className="py-1! sm:py-2!">
              <ul className="divide-y divide-line">
                {sessions.data.map((session) => (
                  <SessionRow key={session.id} session={session} />
                ))}
              </ul>
            </Card>
          </Section>
          <Section title="Weak topics">
            {finished === 0 ? (
              <p className="text-muted">Finish an interview to see your weak topics.</p>
            ) : topics.data ? (
              <WeakTopics topics={topics.data} />
            ) : topics.error ? (
              <LoadError message={topics.error.message} onRetry={topics.refetch} />
            ) : (
              <p role="status" className="text-muted">
                Loading your topics...
              </p>
            )}
          </Section>
        </div>
      )}
    </div>
  )
}

function ModeCard({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <Card className="flex flex-col items-start gap-5">
      <div>
        <h2 className="text-xl font-semibold">{title}</h2>
        <p className="mt-1 text-muted">{text}</p>
      </div>
      {children}
    </Card>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title}>
      <h2 className="mb-4 text-xl font-semibold">{title}</h2>
      {children}
    </section>
  )
}

function SessionRow({ session }: { session: Session }) {
  const name = session.type === 'resume' ? 'Resume interview' : 'Project interview'
  const date = new Date(session.created_at).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })

  return (
    <li>
      <Link
        to={sessionPath(session)}
        className="group flex min-h-16 items-center justify-between gap-4 py-2"
      >
        <span className="shrink-0">
          <span className="block font-semibold group-hover:underline">{name}</span>
          <time dateTime={session.created_at} className="text-muted">
            {date}
          </time>
        </span>
        <SessionState session={session} />
      </Link>
    </li>
  )
}

/** Everything after a submit is on the report page, everything before it on the interview page. */
function sessionPath({ id, status, answered, question_count }: Session): string {
  const submitted =
    status === 'grading' ||
    status === 'completed' ||
    // A submit saves an answer for every question, so this one failed in grading.
    (status === 'failed' && answered === question_count)
  return submitted ? `/interview/${id}/report` : `/interview/${id}`
}

function SessionState({ session }: { session: Session }) {
  switch (session.status) {
    case 'completed':
      return <span className="text-xl font-semibold">{Math.round(session.score ?? 0)}%</span>
    case 'generating':
      return <span className="text-right text-muted">Making questions...</span>
    case 'grading':
      return <span className="text-right text-muted">Checking answers...</span>
    case 'failed':
      return <span className="text-right text-danger">Did not finish</span>
    case 'ready':
      return <span className="text-right text-accent">Ready to start</span>
    case 'in_progress':
      return (
        <span className="text-right text-accent">
          Continue, {session.answered} of {session.question_count} answered
        </span>
      )
  }
}

function WeakTopics({ topics }: { topics: TopicStats[] }) {
  const weak = topics.filter((topic) => topic.weak)
  if (weak.length === 0) {
    return <p className="text-muted">None so far. Every topic is at 50% or more.</p>
  }
  return (
    <Card className="py-1! sm:py-2!">
      <ul className="divide-y divide-line">
        {weak.map(({ topic, score }) => (
          <li key={topic} className="flex min-h-14 items-center justify-between gap-4 py-2">
            <span>{topicName(topic)}</span>
            <span className="font-semibold">{Math.round(score)}%</span>
          </li>
        ))}
      </ul>
    </Card>
  )
}
