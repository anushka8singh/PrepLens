import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { POLL_MS } from '../api/queryClient'
import {
  getTopicStats,
  isSubmitted,
  isWorking,
  listSessions,
  sourceName,
  type Session,
  type TopicStats,
} from '../api/sessions'
import { ButtonLink } from '../components/Button'
import { Card } from '../components/Card'
import { HowItWorks } from '../components/HowItWorks'
import { LoadError } from '../components/LoadError'
import { ScoreBar } from '../components/ScoreBar'
import { ScoreLens } from '../components/ScoreLens'
import { formatDate } from '../format'
import { topicName } from '../topics'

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
        <h1 id="start" className="mb-6 text-4xl font-bold">
          Start an interview
        </h1>
        <div className="grid gap-5 md:grid-cols-2">
          <ModeCard
            title="Resume Interview"
            text="Questions from your skills and projects."
            look="bg-accent"
            picture={<ResumePicture />}
          >
            <ButtonLink to="/new/resume" variant="marker" aria-label="Start a resume interview">
              Start
            </ButtonLink>
          </ModeCard>
          <ModeCard
            title="Project Interview"
            text="Questions from a public GitHub repo."
            look="bg-ink"
            picture={<CodePicture />}
          >
            <ButtonLink to="/new/project" variant="marker" aria-label="Start a project interview">
              Start
            </ButtonLink>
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
        <div className="grid items-start gap-10 lg:grid-cols-[1.8fr_1fr]">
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

type ModeCardProps = {
  title: string
  text: string
  look: string
  picture: ReactNode
  children: ReactNode
}

function ModeCard({ title, text, look, picture, children }: ModeCardProps) {
  return (
    <div
      className={`on-dark relative flex min-h-60 overflow-hidden rounded-card p-6 text-white sm:p-8 ${look}`}
    >
      <div className="relative z-1 flex max-w-[58%] flex-col items-start justify-between gap-6">
        <div>
          <h2 className="text-2xl font-bold sm:text-3xl">{title}</h2>
          <p className="mt-2 text-white/85">{text}</p>
        </div>
        {children}
      </div>
      <svg
        aria-hidden="true"
        viewBox="0 0 200 200"
        className="absolute -right-16 -bottom-7 h-[92%] sm:-right-5"
        fill="none"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {picture}
      </svg>
    </div>
  )
}

function ResumePicture() {
  return (
    <g transform="rotate(7 110 110)">
      <rect x="40" y="14" width="140" height="196" rx="12" fill="#fff" />
      <circle cx="68" cy="44" r="13" fill="var(--color-accent)" />
      <path d="M94 38h56M94 52h34M58 126h100M58 148h84M58 170h94" stroke="var(--color-line)" strokeWidth="8" />
      <path d="M58 88h96" stroke="var(--color-marker)" strokeWidth="18" strokeLinecap="butt" />
      <path d="M62 88h82" stroke="var(--color-ink)" strokeWidth="6" />
    </g>
  )
}

function CodePicture() {
  return (
    <g transform="rotate(-6 110 110)">
      <rect x="26" y="26" width="190" height="170" rx="12" fill="var(--color-accent)" />
      <path d="M26 54h190" stroke="var(--color-ink)" strokeWidth="5" />
      <path d="M44 41h.1M60 41h.1M76 41h.1" stroke="#fff" strokeWidth="9" />
      <path d="M46 78h46M64 100h78M82 144h52M64 166h34" stroke="#aab0ff" strokeWidth="8" />
      <path d="M104 78h36" stroke="#fff" strokeWidth="8" />
      <path d="M74 122h108" stroke="var(--color-marker)" strokeWidth="18" strokeLinecap="butt" />
      <path d="M82 122h86" stroke="var(--color-ink)" strokeWidth="6" />
    </g>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title}>
      <h2 className="mb-4 text-2xl font-bold">{title}</h2>
      {children}
    </section>
  )
}

function SessionRow({ session }: { session: Session }) {
  const interview = session.type === 'resume' ? 'Resume interview' : 'Project interview'
  const name = session.practice ? `Practice from your ${session.type}` : interview

  return (
    <li>
      <Link
        to={`/interview/${session.id}${isSubmitted(session) ? '/report' : ''}`}
        className="group flex min-h-22 items-center justify-between gap-4 py-3"
      >
        <span className="min-w-0">
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="text-lg font-bold group-hover:text-accent group-hover:underline">
              {name}
            </span>{' '}
            <span className="rounded-lg bg-accent-soft px-2.5 py-0.5 font-semibold wrap-anywhere">
              {sourceName(session)}
            </span>
          </span>{' '}
          <time dateTime={session.created_at} className="text-muted">
            {formatDate(session.created_at)}
          </time>
        </span>
        <SessionState session={session} />
      </Link>
    </li>
  )
}

function SessionState({ session }: { session: Session }) {
  switch (session.status) {
    case 'completed':
      return <ScoreLens score={session.score ?? 0} className="text-lg" />
    case 'generating':
      return <span className="text-right text-muted">Almost ready...</span>
    case 'grading':
      return <span className="text-right text-muted">Report on its way...</span>
    case 'failed':
      return <span className="text-right font-semibold text-danger">Did not finish</span>
    case 'ready':
      return <span className="rounded-full bg-marker px-4 py-1.5 text-right font-semibold">Ready to start</span>
    case 'in_progress':
      return (
        <span className="rounded-2xl bg-marker px-4 py-1.5 text-right font-semibold">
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
        {weak.map(({ topic, score, question_count }) => (
          <li key={topic} className="py-4">
            <div className="flex items-center justify-between gap-4">
            <span>
              <span className="block text-lg font-bold">{topicName(topic)}</span>
              <span className="text-muted">
                from {question_count} {question_count === 1 ? 'question' : 'questions'}
              </span>
            </span>
            <span className="text-xl font-bold tabular-nums">{Math.round(score)}%</span>
            </div>
            <ScoreBar score={score} />
          </li>
        ))}
      </ul>
    </Card>
  )
}
