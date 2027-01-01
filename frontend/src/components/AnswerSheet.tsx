import type { PointResult } from '../api/report'
import { MarkedAnswer } from './MarkedAnswer'
import { PointList } from './PointList'
import { ScoreLens } from './ScoreLens'

// 1 covered, 1 partial and 1 missing point are 50%, as in a real report.
const points: PointResult[] = [
  {
    status: 'covered',
    point: 'The server checks the signature',
    quote: 'the server checks the signature of the token',
  },
  {
    status: 'partial',
    point: 'The token has an expiry time',
    quote: 'it stops working after some time',
  },
  { status: 'missing', point: 'How to cancel a token early', quote: '' },
]
const answer =
  'On every request the server checks the signature of the token with a secret key. Also, it stops working after some time.'

/** An example of a graded answer, for the pages before the login. */
export function AnswerSheet() {
  return (
    <figure className="on-light relative w-full max-w-xl rounded-card bg-surface p-6 text-ink shadow-2xl shadow-ink/30 sm:p-9">
      <figcaption className="text-muted">Example from a report</figcaption>
      <p className="mt-3 pr-24 text-xl leading-snug font-bold tracking-tight sm:pr-32 sm:text-2xl">
        You used JWT for login. How does the server know that a token is still valid?
      </p>
      <p className="mt-5 text-lg leading-loose [&_mark]:motion-safe:animate-swipe [&_mark]:motion-safe:[animation-delay:0.4s]">
        <MarkedAnswer answer={answer} points={points} />
      </p>
      <div className="mt-6 border-t border-line pt-5">
        <PointList points={points} quotes={false} />
      </div>
      <ScoreLens
        score={50}
        handle
        className="absolute! -top-5 right-5 text-2xl drop-shadow-lg sm:-top-8 sm:-right-6 sm:text-4xl"
      />
    </figure>
  )
}
