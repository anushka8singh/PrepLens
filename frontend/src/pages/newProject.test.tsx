import { fireEvent, screen, waitFor, within } from '@testing-library/react'

import type { Repo } from '../api/repos'
import { apiError, heading, json, loggedIn, noContent, open, type Answers } from '../test-app'

const LINK = 'https://github.com/asha/library'

const repo = (more: Partial<Repo> = {}): Repo => ({
  id: 'p1',
  status: 'ready',
  owner: 'asha',
  name: 'library',
  created_at: '2026-12-28T10:00:00Z',
  chunks_done: 40,
  chunks_total: 40,
  summary: { description: 'Lends books.', tech_stack: ['Python', 'React'] },
  error: null,
  ...more,
})
const working = (more: Partial<Repo>) => repo({ summary: null, chunks_done: 0, chunks_total: 0, ...more })

const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
const user = (more: Answers): Answers => ({
  'GET /auth/me': loggedIn,
  'GET /sessions': json([]),
  'GET /repos': json([]),
  ...more,
})
const started = json({ id: 'p1', status: 'fetching' }, 202)

// The link

async function openForm(answers: Answers = {}) {
  const app = open('/new/project', user(answers))
  await heading('Add your project')
  return app
}
function send(link = LINK) {
  type('GitHub link', link)
  fireEvent.click(screen.getByRole('checkbox'))
  press('Continue')
}

test('sends the link after consent and shows the progress', async () => {
  const { router, sent } = await openForm({
    'POST /repos': started,
    'GET /repos/p1': json(working({ status: 'fetching' })),
  })
  // The user must know who gets the code before agreeing.
  expect(screen.getByText(/shared with Google.*Groq/)).toBeTruthy()
  send(` ${LINK} `)

  const title = await heading('Getting to know your project')
  expect(document.activeElement).toBe(title)
  expect(router.state.location.search).toBe('?repo=p1')
  expect(sent('POST /repos')).toEqual([{ url: LINK }])
})

test('sends nothing without a link and consent', async () => {
  const { sent } = await openForm()
  press('Continue')
  expect(await screen.findByText(/Enter the link/)).toBeTruthy()
  expect(screen.getByText(/need your permission/)).toBeTruthy()
  expect(document.activeElement).toBe(screen.getByLabelText('GitHub link'))
  expect(sent('POST /repos')).toEqual([])
})

test('shows why the server refused the link, at the link', async () => {
  await openForm({ 'POST /repos': apiError(422, 'REPO_NOT_FOUND', 'Repo not found or private.') })
  send()
  await screen.findByText('Repo not found or private.')
  const input = screen.getByLabelText('GitHub link')
  expect(input.getAttribute('aria-invalid')).toBe('true')
  await waitFor(() => expect(document.activeElement).toBe(input))
})

test.each([
  [503, 'GITHUB_LIMIT'],
  [429, 'DAILY_LIMIT'],
])('a %i is not blamed on the link', async (status, code) => {
  await openForm({ 'POST /repos': apiError(status, code, 'Try later.') })
  send()
  expect((await screen.findByRole('alert')).textContent).toBe('Try later.')
  expect(screen.getByLabelText('GitHub link').hasAttribute('aria-invalid')).toBe(false)
})

// Saved projects

test('a saved project starts again without the link', async () => {
  const { router, sent } = open(
    '/new/project',
    user({ 'GET /repos': json([repo()]), 'GET /repos/p1': json(repo()) }),
  )
  await heading('Choose your project')
  expect(screen.getByRole('heading', { level: 2, name: 'Add another project' })).toBeTruthy()
  const list = within(screen.getByRole('list', { name: 'Your saved projects' }))
  expect(list.getByRole('listitem').textContent).toContain('28 Dec 2026')
  fireEvent.click(screen.getByRole('link', { name: 'Interview me again: asha/library' }))
  await screen.findByLabelText('Technologies')
  expect(router.state.location.pathname).toBe('/new/project/p1/confirm')
  expect(sent('POST /repos')).toEqual([])
})

test('unfinished projects lead to their progress, and the list updates by itself', async () => {
  const answers = user({
    'GET /repos': json([repo({ status: 'embedding' }), repo({ id: 'p2', name: 'shop', status: 'failed' })]),
  })
  open('/new/project', answers)
  const link = await screen.findByRole('link', { name: 'See progress: asha/library' })
  expect(link.getAttribute('href')).toBe('/new/project?repo=p1')
  expect(screen.getByRole('link', { name: 'Try again: asha/shop' }).getAttribute('href')).toBe(
    '/new/project?repo=p2',
  )
  answers['GET /repos'] = json([repo()])
  await screen.findByRole('link', { name: /Interview me again/ }, { timeout: 3500 })
})

test('deletes a saved project only after a confirmation', async () => {
  const answers = user({
    'GET /repos': json([repo()]),
    'DELETE /repos/p1': () => {
      answers['GET /repos'] = json([])
      return noContent()
    },
  })
  const { sent } = open('/new/project', answers)
  await heading('Choose your project')
  press('Delete asha/library')
  expect(screen.getByText(/Delete this project\? Your past interviews and reports stay/)).toBeTruthy()
  expect(sent('DELETE /repos/p1')).toHaveLength(0)
  press('Delete')
  await screen.findByText('asha/library was deleted.')
  await heading('Add your project') // it was the last one
  expect(sent('DELETE /repos/p1')).toHaveLength(1)
})

// The progress

const openProgress = (answers: Answers) => open('/new/project?repo=p1', answers)
const percent = async () =>
  Number((await screen.findByRole('progressbar')).getAttribute('aria-valuenow'))

test.each<[Partial<Repo>, number]>([
  [{ status: 'fetching' }, 4],
  [{ status: 'chunking' }, 10],
  [{ status: 'embedding', chunks_done: 20, chunks_total: 40 }, 53],
  [{ status: 'embedding', chunks_done: 40, chunks_total: 40 }, 95],
])('%o is %i percent', async (more, expected) => {
  openProgress(user({ 'GET /repos/p1': json(working(more)) }))
  expect(await percent()).toBe(expected)
  // The page does not tell how the app works inside.
  expect(document.body.textContent).not.toMatch(/split|parts|search|gemini|\bAI\b/i)
})

test('opens the confirm page when the repo is ready', async () => {
  const answers = user({ 'GET /repos/p1': json(working({ status: 'chunking' })) })
  const { router } = openProgress(answers)
  await percent()
  answers['GET /repos/p1'] = json(repo())
  await screen.findByLabelText('Technologies', {}, { timeout: 3500 })
  expect(router.state.location.pathname).toBe('/new/project/p1/confirm')
})

test('failed work can be tried again, or another repo used', async () => {
  const answers = user({
    'GET /repos/p1': json(working({ status: 'failed', error: 'The AI limit is reached.' })),
    'POST /repos/p1/retry': () => {
      answers['GET /repos/p1'] = json(working({ status: 'fetching' }))
      return started()
    },
  })
  openProgress(answers)
  expect((await screen.findByRole('alert')).textContent).toBe('The AI limit is reached.')
  expect(screen.getByRole('link', { name: 'Use another repo' }).getAttribute('href')).toBe('/new/project')
  press('Try again')
  expect(await percent()).toBe(4)
})

test.each(['/new/project?repo=p1', '/new/project/p1/confirm'])(
  '%s says when there is no such project',
  async (path) => {
    open(path, user({ 'GET /repos/p1': apiError(404, 'REPO_NOT_FOUND') }))
    await heading('Project not found')
  },
)

// The confirm page

const openConfirm = (answers: Answers) => open('/new/project/p1/confirm', user(answers))
const making = {
  'POST /sessions': json({ id: 's1', status: 'generating' }, 202),
  'GET /sessions/s1': json({ id: 's1', type: 'project', status: 'generating', question_count: 7, answered: 0 }),
}

test('a repo that is not ready goes back to the progress', async () => {
  const { router } = openConfirm({ 'GET /repos/p1': json(working({ status: 'fetching' })) })
  await heading('Getting to know your project')
  expect(router.state.location.search).toBe('?repo=p1')
})

test('starts without saving when nothing was changed', async () => {
  const { router, sent } = openConfirm({ 'GET /repos/p1': json(repo()), ...making })
  await screen.findByLabelText('Technologies')
  press('Start interview')
  await screen.findByText('Setting up your interview...')
  expect(router.state.location.pathname).toBe('/interview/s1')
  expect(sent('PATCH /repos/p1')).toEqual([])
  expect(sent('POST /sessions')).toEqual([{ type: 'project', source_id: 'p1', question_count: 7 }])
})

test('saves the corrections before the start', async () => {
  const { sent } = openConfirm({
    'GET /repos/p1': json(repo({ summary: { description: '', tech_stack: ['Python'] } })),
    'PATCH /repos/p1': json(repo()),
    ...making,
  })
  await screen.findByText(/could not write this/)
  type('Technologies', 'Python, Go,, go ')
  type('What the project does', ' Lends books. ')
  fireEvent.click(screen.getByLabelText('6'))
  press('Start interview')
  await screen.findByText('Setting up your interview...')
  expect(sent('PATCH /repos/p1')).toEqual([{ description: 'Lends books.', tech_stack: ['Python', 'Go'] }])
  expect(sent('POST /sessions')).toEqual([{ type: 'project', source_id: 'p1', question_count: 6 }])
})

test('keeps the corrections when the daily limit is reached', async () => {
  openConfirm({
    'GET /repos/p1': json(repo()),
    'PATCH /repos/p1': json(repo({ summary: { description: 'Lends books.', tech_stack: ['Go'] } })),
    'POST /sessions': apiError(429, 'DAILY_LIMIT', 'You can start 5 interviews.'),
  })
  await screen.findByLabelText('Technologies')
  type('Technologies', 'Go')
  press('Start interview')
  expect((await screen.findByRole('alert')).textContent).toBe('You can start 5 interviews.')
  expect(screen.getByLabelText<HTMLInputElement>('Technologies').value).toBe('Go')
})
