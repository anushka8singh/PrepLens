import { fireEvent, screen } from '@testing-library/react'

import type { Session } from '../api/sessions'
import { apiError, json, loggedIn, open } from '../test-app'

const session = (more: Partial<Session>): Session => ({
  id: 'a',
  type: 'resume',
  source_name: 'cv.pdf',
  practice: false,
  status: 'completed',
  question_count: 7,
  answered: 7,
  score: 71.6,
  created_at: '2026-12-12T10:00:00Z',
  error: null,
  ...more,
})

const dashboard = (sessions: Session[], topics: unknown = []) =>
  open('/dashboard', {
    'GET /auth/me': loggedIn,
    'GET /sessions': json(sessions),
    'GET /stats/topics': json(topics),
  })

const row = () => screen.findByRole('link', { name: /interview.*2026/ })

test('a new user sees how to begin', async () => {
  const { sent } = dashboard([])
  expect(await screen.findByText(/no interviews yet/)).toBeTruthy()
  expect(screen.getByText('1. Add your resume or project')).toBeTruthy()
  expect(screen.queryByText('Weak topics')).toBeNull()
  expect(sent('GET /stats/topics')).toEqual([])
})

test.each([
  ['Start a resume interview', '/new/resume'],
  ['Start a project interview', '/new/project'],
])('"%s" opens %s', async (name, href) => {
  dashboard([])
  const start = await screen.findByRole('link', { name })
  expect(start.getAttribute('href')).toBe(href)
})

test('a finished interview shows its date and score, and opens the report', async () => {
  dashboard([session({})])
  const link = await row()
  expect(link.textContent).toContain('12 Dec 2026')
  expect(link.textContent).toContain('72%')
  expect(link.getAttribute('href')).toBe('/interview/a/report')
})

test.each<[Partial<Session>, string, string]>([
  [{ status: 'generating', answered: 0 }, 'Almost ready...', '/interview/a'],
  [{ status: 'ready', answered: 0 }, 'Ready to start', '/interview/a'],
  [{ status: 'in_progress', answered: 2 }, '2 of 7 answered', '/interview/a'],
  [{ status: 'grading' }, 'Report on its way...', '/interview/a/report'],
  [{ status: 'failed', answered: 0 }, 'Did not finish', '/interview/a'],
  [{ status: 'failed' }, 'Did not finish', '/interview/a/report'],
])('an unfinished interview %o leads to the right page', async (more, text, href) => {
  dashboard([session({ score: null, ...more })])
  const link = await row()
  expect(link.textContent).toContain(text)
  expect(link.getAttribute('href')).toBe(href)
  expect(screen.getByText('Finish an interview to see your weak topics.')).toBeTruthy()
})

test('lists only weak topics, with readable names', async () => {
  dashboard(
    [session({})],
    [
      { topic: 'cs_fundamentals', score: 31.2, question_count: 2, weak: true },
      { topic: 'projects', score: 80, question_count: 2, weak: false },
    ],
  )
  expect(await screen.findByText('CS fundamentals')).toBeTruthy()
  expect(screen.getByText('31%')).toBeTruthy()
  expect(screen.getByText('from 2 questions')).toBeTruthy()
  expect(screen.queryByText('Projects')).toBeNull()
})

test('marks practice interviews', async () => {
  dashboard([session({ practice: true }), session({ id: 'b', type: 'project', practice: true })])
  expect(await screen.findByText('Practice from your resume')).toBeTruthy()
  expect(screen.getByText('Practice from your project')).toBeTruthy()
  expect(screen.queryByText('Resume interview')).toBeNull()
})

test('shows which resume or repo each interview was about', async () => {
  dashboard([
    session({}),
    session({ id: 'b', type: 'project', source_name: 'asha/library' }),
    session({ id: 'c', type: 'project', source_name: null }),
  ])
  const rows = await screen.findAllByRole('link', { name: /interview.*2026/ })
  expect(rows[0].textContent).toMatch(/Resume interview.*cv\.pdf/)
  expect(rows[1].textContent).toMatch(/Project interview.*asha\/library/)
  expect(rows[2].textContent).toMatch(/Project interview.*Deleted project/)
})

test('says when no topic is weak', async () => {
  dashboard([session({})], [{ topic: 'projects', score: 80, question_count: 2, weak: false }])
  expect(await screen.findByText(/None so far/)).toBeTruthy()
})

test('updates by itself when grading ends', async () => {
  const answers = {
    'GET /auth/me': loggedIn,
    'GET /sessions': json([session({ status: 'grading', score: null })]),
    'GET /stats/topics': json([{ topic: 'skills', score: 10, question_count: 1, weak: true }]),
  }
  open('/dashboard', answers)
  await screen.findByText('Report on its way...')

  answers['GET /sessions'] = json([session({ score: 40 })])
  expect(await screen.findByText('40%', {}, { timeout: 3500 })).toBeTruthy()
  expect(await screen.findByText('Skills')).toBeTruthy()
})

test('a loading problem can be tried again', async () => {
  const answers = {
    'GET /auth/me': loggedIn,
    'GET /sessions': apiError(500, 'SERVER_ERROR', 'Something went wrong.'),
  }
  open('/dashboard', answers)
  const retry = await screen.findByRole('button', { name: 'Try again' })
  expect(screen.getByRole('link', { name: 'Start a resume interview' })).toBeTruthy()

  answers['GET /sessions'] = json([])
  fireEvent.click(retry)
  expect(await screen.findByText(/no interviews yet/)).toBeTruthy()
})
