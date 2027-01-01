import { fireEvent, screen, waitFor, within } from '@testing-library/react'

import type { Session } from '../api/sessions'
import { apiError, heading, json, loggedIn, noContent, notLoggedIn, open, type Answers } from '../test-app'

const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }))
const fill = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })

// --- Forgot password ---

const guest = (more: Answers = {}): Answers => ({ 'GET /auth/me': notLoggedIn, ...more })

test('the login page leads to the reset email, with careful words', async () => {
  const { sent } = open('/login', guest({ 'POST /auth/forgot-password': json(null, 202) }))
  await heading('Log in')
  fireEvent.click(screen.getByRole('link', { name: 'Forgot your password?' }))
  await heading('Forgot password')
  press('Send me a link')
  expect(await screen.findByText('Enter the email address of your account.')).toBeTruthy()
  expect(sent('POST /auth/forgot-password')).toEqual([])

  fill('Email', ' asha@example.com ')
  press('Send me a link')
  expect(await screen.findByText(/^If asha@example.com belongs to an account/)).toBeTruthy()
  expect(sent('POST /auth/forgot-password')).toEqual([{ email: 'asha@example.com' }])
})

test('too many reset emails show the message of the server', async () => {
  const limit = apiError(429, 'TOO_MANY_RESETS', 'Too many reset emails.')
  open('/forgot-password', guest({ 'POST /auth/forgot-password': limit }))
  await heading('Forgot password')
  fill('Email', 'asha@example.com')
  press('Send me a link')
  expect((await screen.findByRole('alert')).textContent).toBe('Too many reset emails.')
  expect(screen.queryByText(/belongs to an account/)).toBeNull()
})

// --- New password ---

test('a new password ends the login here too and leads to the login page', async () => {
  const answers: Answers = {
    'GET /auth/me': loggedIn,
    'POST /auth/reset-password': () => {
      answers['GET /auth/me'] = notLoggedIn
      return noContent()
    },
  }
  const { router, sent } = open('/reset-password#token=abc-123_x', answers)
  await heading('Set a new password')
  fill('New password', 'short')
  press('Save new password')
  expect(await screen.findByText('Use at least 8 characters.')).toBeTruthy()

  fill('New password', ' a new password ')
  press('Save new password')
  await heading('Log in')
  expect(screen.getByText(/Your password is changed/)).toBeTruthy()
  expect(router.state.location.hash).toBe('')
  expect(sent('POST /auth/reset-password')).toEqual([
    { token: 'abc-123_x', password: ' a new password ' },
  ])
})

test('a used link says so and offers a new one', async () => {
  const used = apiError(400, 'RESET_LINK_INVALID', 'This link does not work any more.')
  open('/reset-password#token=abc', guest({ 'POST /auth/reset-password': used }))
  await heading('Set a new password')
  fill('New password', 'a new password')
  press('Save new password')
  expect((await screen.findByRole('alert')).textContent).toBe('This link does not work any more.')
  fireEvent.click(screen.getByRole('link', { name: 'Get a new one' }))
  await heading('Forgot password')
})

test('a link without a token shows no form', async () => {
  open('/reset-password', guest())
  expect(await screen.findByText(/This link is not complete/)).toBeTruthy()
  expect(screen.queryByLabelText('New password')).toBeNull()
})

// --- Settings ---

const at = '2026-12-12T10:00:00Z'
const interview: Session = {
  id: 's1',
  type: 'resume',
  source_name: 'cv.pdf',
  practice: false,
  status: 'completed',
  question_count: 6,
  answered: 6,
  score: 71.6,
  created_at: at,
  error: null,
}
const settings = (more: Answers = {}): Answers => ({
  'GET /auth/me': loggedIn,
  'GET /resumes': json([{ id: 'r1', status: 'ready', file_name: 'cv.pdf', created_at: at }]),
  'GET /repos': json([{ id: 'p1', status: 'ready', owner: 'asha', name: 'library', created_at: at }]),
  'GET /sessions': json([interview, { ...interview, id: 's2' }]),
  ...more,
})

test.each([
  ['Resumes', 'cv.pdf', /reports stay/, 'DELETE /resumes/r1'],
  ['Projects', 'asha/library', /reports stay/, 'DELETE /repos/p1'],
])('%s can be deleted after a question', async (list, name, question, request) => {
  const { sent } = open('/settings', settings({ [request]: noContent }))
  await screen.findByRole('list', { name: list })
  press(`Delete ${name}`)
  expect(screen.getByText(question)).toBeTruthy()
  expect(sent(request)).toEqual([])
  press('Delete')
  const message = await screen.findByText(`${name} was deleted.`)
  expect(sent(request)).toHaveLength(1)
  expect(screen.queryByRole('list', { name: list })).toBeNull()
  expect(screen.getByText('Nothing saved.')).toBeTruthy()
  await waitFor(() => expect(document.activeElement?.contains(message)).toBe(true))
})

test('each interview is deleted on its own', async () => {
  const { sent } = open(
    '/settings',
    settings({ 'DELETE /sessions/s1': noContent, 'DELETE /sessions/s2': noContent }),
  )
  const list = await screen.findByRole('list', { name: 'Interviews' })
  expect(within(list).getAllByText(/Score 72%/)).toHaveLength(2)
  for (const left of [1, 0]) {
    fireEvent.click(screen.getAllByRole('button', { name: /^Delete Resume interview of/ })[0])
    expect(screen.getByText(/with its questions, answers and report/)).toBeTruthy()
    press('Delete')
    await waitFor(() =>
      expect(screen.queryAllByRole('button', { name: /^Delete Resume interview/ })).toHaveLength(left),
    )
    // Both have the same name, and the message gets the focus each time.
    await waitFor(() =>
      expect(document.activeElement?.textContent).toMatch(/Resume interview of .* was deleted/),
    )
  }
  expect(sent('DELETE /sessions/s1')).toHaveLength(1)
  expect(sent('DELETE /sessions/s2')).toHaveLength(1)
})

test('one list that fails does not hide the others', async () => {
  open('/settings', settings({ 'GET /repos': apiError(500, 'SERVER_ERROR', 'Broken.') }))
  expect(await screen.findByText('cv.pdf')).toBeTruthy()
  expect((await screen.findByRole('alert')).textContent).toBe('Broken.')
})

test('the account is deleted only after typing the username', async () => {
  const { router, sent } = open('/settings', settings({ 'DELETE /auth/me': noContent }))
  await heading('Settings')
  press('Delete my account')
  press('Delete everything')
  expect(await screen.findByText('Type asha to delete your account.')).toBeTruthy()
  fill('Your username, to confirm', 'ravi')
  press('Delete everything')
  expect(sent('DELETE /auth/me')).toEqual([])

  sessionStorage.setItem('draft:q1', '{"text":"private"}')
  fill('Your username, to confirm', ' Asha ')
  press('Delete everything')
  await screen.findByRole('link', { name: 'Create an account' })
  expect(router.state.location.pathname).toBe('/')
  expect(sent('DELETE /auth/me')).toHaveLength(1)
  expect(sessionStorage.length).toBe(0)
  expect(screen.queryByRole('link', { name: 'Settings' })).toBeNull()
})

test('a failed delete keeps the account and says so', async () => {
  open('/settings', settings({ 'DELETE /auth/me': apiError(500, 'SERVER_ERROR', 'Try again.') }))
  await heading('Settings')
  press('Delete my account')
  fill('Your username, to confirm', 'asha')
  press('Delete everything')
  expect((await screen.findByRole('alert')).textContent).toBe('Try again.')
  press('Keep my account')
  expect(screen.queryByLabelText('Your username, to confirm')).toBeNull()
})
