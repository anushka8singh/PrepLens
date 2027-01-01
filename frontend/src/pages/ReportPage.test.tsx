import { fireEvent, screen, waitFor, within } from '@testing-library/react'

import type { QuestionReport, Report } from '../api/report'
import { apiError, heading, json, loggedIn, noContent, open, type Answers } from '../test-app'

const question = (more: Partial<QuestionReport>): QuestionReport => ({
  position: 1,
  topic: 'projects',
  difficulty: 'easy',
  text: 'Why Redis?',
  source: { line: 'Added Redis caching' },
  answer_id: 'a1',
  answer: 'It keeps hot data in memory.',
  score: 50,
  points: [
    { point: 'Data is in memory', status: 'covered', quote: 'hot data in memory' },
    { point: 'Entries expire', status: 'partial', quote: 'keeps' },
    { point: 'Cache invalidation', status: 'missing', quote: '' },
  ],
  feedback: 'Add how entries expire.',
  sample_answer: 'Redis stores data in memory with a TTL.',
  disputed: false,
  ...more,
})

const REPORT: Report = {
  id: 's1',
  type: 'resume',
  submitted_at: '2026-12-28T10:00:00Z',
  score: 24.6,
  topic_scores: { projects: 50, cs_fundamentals: 0 },
  weak_topics: ['cs_fundamentals'],
  questions: [
    question({}),
    question({
      position: 2,
      topic: 'cs_fundamentals',
      text: 'What is a thread?',
      answer_id: 'a2',
      answer: '',
      score: 0,
      points: [{ point: 'Shares memory', status: 'missing', quote: '' }],
      feedback: 'No answer was given.',
    }),
  ],
}

const session = (status: string, more = {}) =>
  json({ id: 's1', type: 'resume', status, question_count: 2, answered: 2, error: null, ...more })

const answers = (more: Answers = {}): Answers => ({
  'GET /auth/me': loggedIn,
  'GET /sessions/s1': session('completed'),
  'GET /sessions/s1/report': json(REPORT),
  ...more,
})
const openReport = (more?: Answers) => open('/interview/s1/report', answers(more))

test('shows the overall score, topic scores and weak topics', async () => {
  openReport()
  expect(await screen.findByText('25%')).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'Weak topics' }).nextSibling?.textContent).toBe(
    'CS fundamentals',
  )
  const topics = screen.getAllByRole('listitem').slice(0, 2)
  expect(topics.map((topic) => topic.textContent)).toEqual([
    'CS fundamentals (weak)0%', // the weakest first
    'Projects50%',
  ])
  expect(screen.getByRole('link', { name: 'Practise again' }).getAttribute('href')).toBe(
    '/new/resume',
  )
})

test('shows everything about an answered question, with the status in words', async () => {
  openReport()
  const card = within(await screen.findByRole('article', { name: 'Why Redis?' }))
  for (const text of [
    'From your resume: Added Redis caching',
    'Add how entries expire.',
    'Redis stores data in memory with a TTL.',
  ]) {
    expect(card.getByText(text)).toBeTruthy()
  }
  const answer = card.getByText('hot data in memory').parentElement!
  expect(answer.textContent).toBe('It keeps hot data in memory.')
  expect([...answer.querySelectorAll('mark')].map((mark) => mark.textContent)).toEqual([
    'keeps',
    'hot data in memory',
  ])
  expect(card.getAllByRole('listitem').map((point) => point.textContent)).toEqual([
    'Covered: Data is in memoryYou said: “hot data in memory”',
    'Partly covered: Entries expireYou said: “keeps”',
    'Missing: Cache invalidation',
  ])
})

test('an empty answer has a sample answer but nothing to disagree with', async () => {
  openReport()
  const card = within(await screen.findByRole('article', { name: 'What is a thread?' }))
  expect(card.getByText('You did not answer this question.')).toBeTruthy()
  expect(card.getByText('Sample answer')).toBeTruthy()
  expect(card.queryByRole('button')).toBeNull()
})

test('"I disagree" is sent once and stays visible', async () => {
  const { sent } = openReport({ 'POST /answers/a1/dispute': noContent })
  fireEvent.click(await screen.findByRole('button', { name: /I disagree/ }))
  const reply = await screen.findByText(/You disagreed with this grading/)
  await waitFor(() => expect(document.activeElement).toBe(reply))
  expect(screen.queryByRole('button', { name: /I disagree/ })).toBeNull()
  expect(sent('POST /answers/a1/dispute')).toHaveLength(1)
})

test('a failed "I disagree" can be tried again', async () => {
  openReport({ 'POST /answers/a1/dispute': apiError(500, 'SERVER_ERROR', 'Something went wrong.') })
  fireEvent.click(await screen.findByRole('button', { name: /I disagree/ }))
  expect((await screen.findByRole('alert')).textContent).toBe('Something went wrong.')
  expect(screen.getByRole('button', { name: /I disagree/ })).toHaveProperty('disabled', false)
})

test('waits while grading, then shows the report', async () => {
  const all = answers({ 'GET /sessions/s1': session('grading') })
  const { sent } = open('/interview/s1/report', all)
  await screen.findByText('Your report is on its way...')
  expect(sent('GET /sessions/s1/report')).toEqual([])

  all['GET /sessions/s1'] = session('completed')
  expect(await screen.findByText('25%', {}, { timeout: 3500 })).toBeTruthy()
})

test('failed grading can be tried again', async () => {
  const all = answers({
    'GET /sessions/s1': session('failed', { error: 'Your answers are saved.' }),
    'POST /sessions/s1/retry': () => {
      all['GET /sessions/s1'] = session('grading')
      return Response.json({ id: 's1', status: 'grading' }, { status: 202 })
    },
  })
  open('/interview/s1/report', all)
  expect((await screen.findByRole('alert')).textContent).toBe('Your answers are saved.')
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('Your report is on its way...')).toBeTruthy()
})

test('an interview that is not submitted opens its questions', async () => {
  const { router } = openReport({
    'GET /sessions/s1': session('in_progress', { answered: 0 }),
    'GET /sessions/s1/next': json({
      done: false,
      total: 2,
      position: 1,
      question: { id: 'q1', topic: 'projects', text: 'Why Redis?', code: null },
    }),
  })
  await heading('Why Redis?')
  expect(router.state.location.pathname).toBe('/interview/s1')
})

test('an unknown interview is not found', async () => {
  openReport({ 'GET /sessions/s1': apiError(404, 'SESSION_NOT_FOUND') })
  await heading('Interview not found')
})

test('a project report shows the code of each question as text', async () => {
  const source = { file: 'app/cache.ts', start_line: 7, end_line: 7, code: "el.innerHTML = '<b>hi</b>'" }
  const questions = [question({ source })]
  openReport({ 'GET /sessions/s1/report': json({ ...REPORT, type: 'project', questions }) })
  const card = within(await screen.findByRole('article', { name: 'Why Redis?' }))
  expect(card.getByRole('region', { name: 'Code from app/cache.ts' }).textContent).toBe(`${source.code}\n`)
  expect(card.getByRole('figure').textContent).toContain('app/cache.ts, line 7')
  expect(card.queryByText(/From your resume/)).toBeNull()
  expect(screen.getByRole('link', { name: 'Practise again' }).getAttribute('href')).toBe('/new/project')
})

test('practises the weak topics in a new interview', async () => {
  const { router, sent } = openReport({
    'POST /sessions/s1/practice': json({ id: 's2', status: 'generating' }, 202),
    'GET /sessions/s2': json({ id: 's2', type: 'resume', status: 'generating', question_count: 4, answered: 0 }),
  })
  fireEvent.click(await screen.findByRole('button', { name: 'Practise weak topics' }))
  await screen.findByText('Setting up your interview...')
  expect(router.state.location.pathname).toBe('/interview/s2')
  expect(sent('POST /sessions/s1/practice')).toEqual([undefined])
})

test('says why the practice cannot start', async () => {
  openReport({ 'POST /sessions/s1/practice': apiError(409, 'SOURCE_DELETED', 'It was deleted.') })
  fireEvent.click(await screen.findByRole('button', { name: 'Practise weak topics' }))
  expect((await screen.findByRole('alert')).textContent).toBe('It was deleted.')
  expect(screen.getByRole('button', { name: 'Practise weak topics' })).toBeTruthy()
})

test('there is no practice without a weak topic', async () => {
  openReport({ 'GET /sessions/s1/report': json({ ...REPORT, weak_topics: [] }) })
  await screen.findByText(/None. Every topic/)
  expect(screen.queryByRole('button', { name: 'Practise weak topics' })).toBeNull()
})
