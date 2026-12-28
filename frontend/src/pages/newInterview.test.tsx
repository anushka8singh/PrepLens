import { fireEvent, screen, waitFor, within } from '@testing-library/react'

import type { ParsedResume, Resume } from '../api/resumes'
import type { Session } from '../api/sessions'
import { apiError, heading, json, loggedIn, open, type Answers } from '../test-app'
import { splitList } from './ConfirmForm'

const PARSED: ParsedResume = {
  skills: ['Python', 'React'],
  projects: [{ name: 'Tracker', description: 'Marks attendance.', tech_stack: ['FastAPI'] }],
  experience: [],
  education: [],
}

const resume = (more: Partial<Resume> = {}): Resume => ({
  id: 'r1',
  status: 'ready',
  file_name: 'my cv.pdf',
  created_at: '2026-12-28T10:00:00Z',
  parsed: PARSED,
  error: null,
  ...more,
})

const session = (more: Partial<Session> = {}): Session => ({
  id: 's1',
  type: 'resume',
  status: 'generating',
  question_count: 7,
  answered: 0,
  score: null,
  created_at: '2026-12-28T10:00:00Z',
  error: null,
  ...more,
})

const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
const user = (more: Answers): Answers => ({
  'GET /auth/me': loggedIn,
  'GET /sessions': json([]),
  ...more,
})

// Upload

const pdf = new File(['%PDF-1.7'], 'my cv.pdf', { type: 'application/pdf' })

async function openUpload(answers: Answers = {}) {
  const app = open('/new/resume', user(answers))
  await heading('Upload your resume')
  return app
}
const choose = (file: File) =>
  fireEvent.change(screen.getByLabelText('Resume'), { target: { files: [file] } })
const agree = () => fireEvent.click(screen.getByRole('checkbox'))

test('uploads a PDF after consent and opens the confirm page', async () => {
  const { router, sent } = await openUpload({
    'POST /resumes': json({ id: 'r1', status: 'processing' }, 202),
    'GET /resumes/r1': json(resume()),
  })
  choose(pdf)
  agree()
  press('Upload resume')

  await screen.findByLabelText('Skills')
  expect(router.state.location.pathname).toBe('/new/resume/r1/confirm')
  expect((sent('POST /resumes')[0] as FormData).get('file')).toBeInstanceOf(File)
})

test('sends nothing without consent', async () => {
  const { sent } = await openUpload()
  choose(pdf)
  press('Upload resume')

  expect(await screen.findByText(/need your permission/)).toBeTruthy()
  expect(document.activeElement).toBe(screen.getByRole('checkbox'))
  expect(sent('POST /resumes')).toEqual([])
})

const large = new File(['%PDF-1.7'], 'large.pdf', { type: 'application/pdf' })
Object.defineProperty(large, 'size', { value: 5 * 1024 * 1024 + 1 })

test.each([
  ['an image', new File(['x'], 'cv.png', { type: 'image/png' }), /not a PDF/],
  ['a large file', large, /larger than 5 MB/],
])('refuses %s at once', async (_name, file, message) => {
  const { sent } = await openUpload()
  choose(file)
  expect(await screen.findByText(message)).toBeTruthy()
  agree()
  press('Upload resume')
  expect(sent('POST /resumes')).toEqual([])

  choose(pdf)
  expect(screen.queryByText(message)).toBeNull()
})

test('accepts a PDF whose type the computer does not know', async () => {
  await openUpload()
  choose(new File(['%PDF-1.7'], 'CV.PDF'))
  expect(screen.queryByText(/not a PDF/)).toBeNull()
})

test('shows why the server refused the file, at the file', async () => {
  await openUpload({ 'POST /resumes': apiError(422, 'RESUME_NO_TEXT', 'Maybe a scanned PDF.') })
  choose(pdf)
  agree()
  press('Upload resume')

  await screen.findByText('Maybe a scanned PDF.')
  const input = screen.getByLabelText('Resume')
  expect(input.getAttribute('aria-invalid')).toBe('true')
  await waitFor(() => expect(document.activeElement).toBe(input))
})

test('a server problem is not blamed on the file', async () => {
  await openUpload({ 'POST /resumes': apiError(500, 'SERVER_ERROR', 'Something went wrong.') })
  choose(pdf)
  agree()
  press('Upload resume')
  expect((await screen.findByRole('alert')).textContent).toBe('Something went wrong.')
  expect(screen.getByLabelText('Resume').hasAttribute('aria-invalid')).toBe(false)
})

// Confirm

const openConfirm = (answers: Answers) => open('/new/resume/r1/confirm', user(answers))

test('waits for the resume, then stops asking', async () => {
  const answers = user({ 'GET /resumes/r1': json(resume({ status: 'processing', parsed: null })) })
  const { sent } = open('/new/resume/r1/confirm', answers)
  await screen.findByText('Reading your resume...')

  answers['GET /resumes/r1'] = json(resume())
  await screen.findByLabelText('Skills', {}, { timeout: 3500 })
  const asked = sent('GET /resumes/r1').length
  await new Promise((resolve) => setTimeout(resolve, 2300))
  expect(sent('GET /resumes/r1')).toHaveLength(asked)
}, 10_000)

test('a failed resume can be tried again', async () => {
  const answers = user({
    'GET /resumes/r1': json(resume({ status: 'failed', parsed: null, error: 'AI limit.' })),
    'POST /resumes/r1/retry': () => {
      answers['GET /resumes/r1'] = json(resume({ status: 'processing', parsed: null }))
      return Response.json({ id: 'r1', status: 'processing' }, { status: 202 })
    },
  })
  open('/new/resume/r1/confirm', answers)
  expect((await screen.findByRole('alert')).textContent).toBe('AI limit.')
  expect(screen.getByRole('link', { name: 'Upload another resume' })).toBeTruthy()
  press('Try again')
  expect(await screen.findByText('Reading your resume...')).toBeTruthy()
})

test.each([
  [404, 'RESUME_NOT_FOUND'],
  [422, 'INVALID_INPUT'],
])('a resume that gives %i is not found', async (status, code) => {
  openConfirm({ 'GET /resumes/r1': apiError(status, code) })
  await heading('Resume not found')
})

test('starts without saving when nothing was changed', async () => {
  const { router, sent } = openConfirm({
    'GET /resumes/r1': json(resume()),
    'POST /sessions': json({ id: 's1', status: 'generating' }, 202),
    'GET /sessions/s1': json(session()),
  })
  await screen.findByLabelText('Skills')
  press('Start interview')

  await screen.findByText('Making your questions...')
  expect(router.state.location.pathname).toBe('/interview/s1')
  expect(sent('PATCH /resumes/r1')).toEqual([])
  expect(sent('POST /sessions')).toEqual([{ type: 'resume', source_id: 'r1', question_count: 7 }])
})

test('saves the corrections before the start', async () => {
  const { sent } = openConfirm({
    'GET /resumes/r1': json(resume()),
    'PATCH /resumes/r1': json(resume()),
    'POST /sessions': json({ id: 's1', status: 'generating' }, 202),
    'GET /sessions/s1': json(session()),
  })
  await screen.findByLabelText('Skills')
  type('Skills', 'Python, SQL,, python ')
  press('Add a project')
  const added = within(screen.getByRole('group', { name: 'Project 2' }))
  expect(document.activeElement).toBe(added.getByLabelText('Project name'))
  fireEvent.change(added.getByLabelText('Project name'), { target: { value: ' Shop ' } })
  fireEvent.change(added.getByLabelText('Technologies'), { target: { value: 'Go' } })
  press('Remove project 1')
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Add a project' }))
  press('Add a project') // left empty, so it is not saved
  fireEvent.click(screen.getByLabelText('8'))
  press('Start interview')

  await screen.findByText('Making your questions...')
  expect(sent('PATCH /resumes/r1')).toEqual([
    {
      skills: ['Python', 'SQL'],
      projects: [{ name: 'Shop', description: '', tech_stack: ['Go'] }],
    },
  ])
  expect(sent('POST /sessions')).toEqual([{ type: 'resume', source_id: 'r1', question_count: 8 }])
})

test('asks for a missing project name and for some content', async () => {
  const { sent } = openConfirm({ 'GET /resumes/r1': json(resume()) })
  await screen.findByLabelText('Skills')
  type('Project name', ' ')
  press('Start interview')
  expect(await screen.findByText('Give this project a name.')).toBeTruthy()
  expect(document.activeElement).toBe(screen.getByLabelText('Project name'))

  press('Remove project 1')
  type('Skills', ' , ')
  press('Start interview')
  expect(await screen.findByText(/at least one skill or project/)).toBeTruthy()
  expect(sent('POST /sessions')).toEqual([])
})

test('keeps the corrections when the daily limit is reached', async () => {
  openConfirm({
    'GET /resumes/r1': json(resume()),
    'PATCH /resumes/r1': json(resume({ parsed: { ...PARSED, skills: ['Rust'] } })),
    'POST /sessions': apiError(429, 'DAILY_LIMIT', 'You can start 5 interviews.'),
  })
  await screen.findByLabelText('Skills')
  type('Skills', 'Rust')
  press('Start interview')
  expect((await screen.findByRole('alert')).textContent).toBe('You can start 5 interviews.')
  expect(screen.getByLabelText<HTMLTextAreaElement>('Skills').value).toBe('Rust')
})

test('splits a list at commas and new lines', () => {
  expect(splitList(' React, SQL,\nreact,, Node.js ')).toEqual(['React', 'SQL', 'Node.js'])
  expect(splitList('')).toEqual([])
})

// Waiting for the questions

test('waits until the questions are ready', async () => {
  const answers = user({ 'GET /sessions/s1': json(session()) })
  open('/interview/s1', answers)
  await screen.findByText('Making your questions...')
  answers['GET /sessions/s1/next'] = json({
    done: false,
    total: 7,
    position: 1,
    question: { id: 'q1', topic: 'skills', text: 'Why React?', code: null },
  })
  answers['GET /sessions/s1'] = json(session({ status: 'ready' }))
  expect(await screen.findByText('Why React?', {}, { timeout: 3500 })).toBeTruthy()
})

test('failed questions can be tried again', async () => {
  const answers = user({
    'GET /sessions/s1': json(session({ status: 'failed', error: 'Not enough questions.' })),
    'POST /sessions/s1/retry': () => {
      answers['GET /sessions/s1'] = json(session())
      return Response.json({ id: 's1', status: 'generating' }, { status: 202 })
    },
  })
  open('/interview/s1', answers)
  expect((await screen.findByRole('alert')).textContent).toBe('Not enough questions.')
  press('Try again')
  expect(await screen.findByText('Making your questions...')).toBeTruthy()
})

test('a submitted interview opens its report', async () => {
  const { router } = open(
    '/interview/s1',
    user({ 'GET /sessions/s1': json(session({ status: 'completed', answered: 7, score: 50 })) }),
  )
  await heading('Your report')
  expect(router.state.location.pathname).toBe('/interview/s1/report')
})
