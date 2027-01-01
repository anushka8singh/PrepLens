/** Shows a score as a bar. The number must be next to it as text. */
export function ScoreBar({ score }: { score: number }) {
  return (
    <div aria-hidden="true" className="mt-2 h-2.5 overflow-hidden rounded-full bg-line">
      <div className="h-full rounded-full bg-accent" style={{ width: `${score}%` }} />
    </div>
  )
}
