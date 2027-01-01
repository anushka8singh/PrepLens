import type { PointResult } from '../api/report'

type Part = { text: string; status?: 'covered' | 'partial' }

/**
 * Finds the quotes of the grading in the answer. The server compares words only,
 * so case and punctuation between the words may differ here too.
 */
export function markQuotes(answer: string, points: PointResult[]): Part[] {
  const found: { start: number; end: number; status: 'covered' | 'partial' }[] = []
  // Covered first: where two quotes overlap, the better one stays.
  for (const status of ['covered', 'partial'] as const) {
    for (const point of points) {
      const words = point.quote.match(/[\p{L}\p{N}\p{M}]+/gu)
      if (point.status !== status || !words) continue
      const pattern = new RegExp(
        `(?<![\\p{L}\\p{N}])${words.join('[^\\p{L}\\p{N}]+')}(?![\\p{L}\\p{N}])`,
        'iu',
      )
      const match = pattern.exec(answer)
      if (!match) continue
      const start = match.index
      const end = start + match[0].length
      if (found.every((other) => end <= other.start || start >= other.end)) {
        found.push({ start, end, status })
      }
    }
  }

  const parts: Part[] = []
  let position = 0
  for (const { start, end, status } of found.sort((a, b) => a.start - b.start)) {
    if (start > position) parts.push({ text: answer.slice(position, start) })
    parts.push({ text: answer.slice(start, end), status })
    position = end
  }
  if (position < answer.length) parts.push({ text: answer.slice(position) })
  return parts
}

/** The user's answer with the words that earned points marked in it. */
export function MarkedAnswer({ answer, points }: { answer: string; points: PointResult[] }) {
  return markQuotes(answer, points).map(({ text, status }, index) =>
    status ? (
      <mark key={index} className={status === 'covered' ? 'marker' : 'marker-partial'}>
        {text}
      </mark>
    ) : (
      text
    ),
  )
}
