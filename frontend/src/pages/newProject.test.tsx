import { fireEvent, screen, waitFor } from '@testing-library/react'

import type { Repo } from '../api/repos'
import { apiError, heading, json, loggedIn, open, type Answers } from '../test-app'

const LINK = 'https://github.com/asha/library'

const repo = (more: Partial<Repo> = {}): Repo => ({
  id: 'p1',
  status: 'ready',
  owner: 'asha',
  name: 'library',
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
  press('Read my code')
}

test('sends the link after consent and shows the progress', async () => {
  const { router, sent } = await openForm({
    'POST /repos': started,
    'GET /repos/p1': json(working({ status: 'fetching' })),
  })
  send(` ${LINK} `)

  const title = await heading('Reading your project')
  expect(document.activeElement).toBe(title)
  expect(router.state.location.search).toBe('?repo=p1')
  expect(sent('POST /repos')).toEqual([{ url: LINK }])
})

test('sends nothing without a link and consent', async () => {
  const { sent } = await openForm()
  press('Read my code')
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

// The progress

const openProgress = (answers: Answers) => open('/new/project?repo=p1', answers)
const step = () =>
  waitFor(() => {
    const current = document.querySelector('[aria-current="step"]')
    expect(current).toBeTruthy()
    return current!.textContent
  })

test.each<[Partial<Repo>, string]>([
  [{ status: 'fetching' }, 'Get the code from GitHub'],
  [{ status: 'chunking' }, 'Split it into parts'],
  [{ status: 'embedding', chunks_done: 10, chunks_total: 40 }, 'Prepare the parts for search'],
  [{ status: 'embedding', chunks_done: 40, chunks_total: 40 }, 'Describe the project'],
])('%o is the step "%s"', async (more, text) => {
  openProgress(user({ 'GET /repos/p1': json(working(more)) }))
  expect(await step()).toBe(text)
  const counts = more.chunks_done === 10
  expect(screen.queryAllByText('Parts 10 / 40')).toHaveLength(counts ? 1 : 0)
})

test('opens the confirm page when the repo is ready', async () => {
  const answers = user({ 'GET /repos/p1': json(working({ status: 'chunking' })) })
  const { router } = openProgress(answers)
  await step()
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
  expect(await step()).toBe('Get the code from GitHub')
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
  await heading('Reading your project')
  expect(router.state.location.search).toBe('?repo=p1')
})

test('starts without saving when nothing was changed', async () => {
  const { router, sent } = openConfirm({ 'GET /repos/p1': json(repo()), ...making })
  await screen.findByLabelText('Technologies')
  press('Start interview')
  await screen.findByText('Making your questions...')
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
  await screen.findByText('Making your questions...')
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
