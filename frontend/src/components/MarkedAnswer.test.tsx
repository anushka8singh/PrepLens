import { markQuotes } from './MarkedAnswer'

const point = (status: 'covered' | 'partial' | 'missing', quote: string) => ({
  point: 'Any point',
  status,
  quote,
})

test('marks the quotes and keeps every letter of the answer', () => {
  const answer = 'I used Redis, so reads are fast. It expires.'
  const parts = markQuotes(answer, [
    point('partial', 'it expires'),
    point('covered', 'used redis so reads'),
    point('missing', ''),
  ])
  expect(parts).toEqual([
    { text: 'I ' },
    { text: 'used Redis, so reads', status: 'covered' },
    { text: ' are fast. ' },
    { text: 'It expires', status: 'partial' },
    { text: '.' },
  ])
  expect(parts.map(({ text }) => text).join('')).toBe(answer)
})

test('a covered quote wins over a partial one in the same place', () => {
  const parts = markQuotes('hot data in memory', [
    point('partial', 'data in'),
    point('covered', 'hot data'),
  ])
  expect(parts).toEqual([{ text: 'hot data', status: 'covered' }, { text: ' in memory' }])
})

test('marks whole words only, and nothing that is not there', () => {
  const answer = 'I like JavaScript (a+b).'
  expect(markQuotes(answer, [point('covered', 'Java')])).toEqual([{ text: answer }])
  expect(markQuotes(answer, [point('covered', '(.*)')])).toEqual([{ text: answer }])
})
