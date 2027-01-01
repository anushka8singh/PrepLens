import { fireEvent, screen, waitFor } from '@testing-library/react'

import {
  apiError,
  heading,
  json,
  loggedIn,
  noContent,
  notLoggedIn,
  open,
  USER,
  type Answers,
} from '../test-app'

const guest = (more: Answers = {}): Answers => ({
  'GET /auth/me': notLoggedIn,
  'GET /sessions': json([]),
  ...more,
})

function fill(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))

async function openSignup(answers: Answers) {
  const app = open('/signup', answers)
  await heading('Create your account')
  fill('Username', ' asha ')
  fill('Email', 'asha@example.com')
  fill('Password', ' long password ')
  return app
}

test('signup opens the dashboard and does not change the password', async () => {
  const { router, sent } = await openSignup(guest({ 'POST /auth/signup': json(USER, 201) }))
  press('Sign up')

  await heading('Start an interview')
  expect(router.state.location.pathname).toBe('/dashboard')
  expect(sent('POST /auth/signup')).toEqual([
    { username: 'asha', email: 'asha@example.com', password: ' long password ' },
  ])
})

test('signup finds mistakes without a request and moves to the first one', async () => {
  const { sent } = await openSignup(guest())
  fill('Email', 'asha')
  fill('Password', 'short')
  press('Sign up')

  expect(await screen.findByText('Use at least 8 characters.')).toBeTruthy()
  expect(document.activeElement).toBe(screen.getByLabelText('Email'))
  expect(sent('POST /auth/signup')).toEqual([])
})

test.each([
  ['USERNAME_TAKEN', 409, 'This username is taken.', 'Username'],
  ['EMAIL_TAKEN', 409, 'This email is in use.', 'Email'],
  ['INVALID_INPUT', 422, 'email: This email is not valid.', 'Email'],
])('signup shows %s at its field and keeps the text', async (code, status, message, label) => {
  await openSignup(guest({ 'POST /auth/signup': apiError(status, code, message) }))
  press('Sign up')

  await screen.findByText(message.replace('email: ', ''))
  const input = screen.getByLabelText<HTMLInputElement>(label)
  expect(input.getAttribute('aria-invalid')).toBe('true')
  await waitFor(() => expect(document.activeElement).toBe(input))
  expect(input.value).toContain('asha')
  expect(screen.queryByRole('alert')).toBeNull()
})

test('signup says when there are too many new accounts', async () => {
  const message = 'Too many new accounts from your network. Please try again later.'
  await openSignup(guest({ 'POST /auth/signup': apiError(429, 'TOO_MANY_SIGNUPS', message) }))
  press('Sign up')
  expect((await screen.findByRole('alert')).textContent).toBe(message)
})

test('login returns to the page the user wanted', async () => {
  const { router } = open('/settings', guest({ 'POST /auth/login': loggedIn }))
  await heading('Log in')
  fill('Username', 'asha')
  fill('Password', 'long password')
  press('Log in')

  await heading('Settings')
  expect(router.state.location.pathname).toBe('/settings')
})

test('login shows a wrong password and an unreachable server', async () => {
  const answers = guest({ 'POST /auth/login': apiError(401, 'WRONG_LOGIN', 'Incorrect.') })
  open('/login', answers)
  await heading('Log in')
  fill('Username', 'asha')
  fill('Password', 'wrong password')
  press('Log in')
  expect((await screen.findByRole('alert')).textContent).toBe('Incorrect.')

  answers['POST /auth/login'] = () => Promise.reject(new TypeError('Failed to fetch'))
  press('Log in')
  expect(await screen.findByText(/could not reach the server/)).toBeTruthy()
})

test('login asks for empty fields', async () => {
  const { sent } = open('/login', guest())
  await heading('Log in')
  press('Log in')
  expect(await screen.findByText('Enter your username.')).toBeTruthy()
  expect(screen.getByText('Enter your password.')).toBeTruthy()
  expect(sent('POST /auth/login')).toEqual([])
})

test.each(['/login', '/signup'])('%s sends a logged-in user to the dashboard', async (path) => {
  open(path, guest({ 'GET /auth/me': loggedIn }))
  await heading('Start an interview')
})

test('logout opens the landing page, and the next user sees only their own data', async () => {
  const old = { id: '9', type: 'resume', status: 'completed', question_count: 6, answered: 6 }
  const answers = guest({
    'GET /auth/me': loggedIn,
    'GET /sessions': json([{ ...old, score: 87, created_at: '2026-12-01T10:00:00Z', error: null }]),
    'GET /stats/topics': json([]),
    'POST /auth/logout': noContent,
    'POST /auth/login': json({ ...USER, id: '2' }),
  })
  const { router, sent } = open('/dashboard', answers)
  await screen.findByText('87%')
  press('Log out')

  await screen.findByRole('link', { name: 'Create an account' })
  expect(router.state.location.pathname).toBe('/')

  const before = sent('GET /sessions').length
  let finish = (_: Response) => {}
  answers['GET /sessions'] = () => new Promise((resolve) => (finish = resolve))
  fireEvent.click(screen.getAllByRole('link', { name: 'Log in' })[0])
  await heading('Log in')
  expect(router.state.location.state).toBeNull()
  fill('Username', 'ravi')
  fill('Password', 'long password')
  press('Log in')
  await heading('Start an interview')
  expect(screen.queryByText('87%')).toBeNull()
  await waitFor(() => expect(sent('GET /sessions').length).toBeGreaterThan(before))
  finish(Response.json([]))
  expect(await screen.findByText(/no interviews yet/)).toBeTruthy()
})

test('a failed logout says that the user is still logged in', async () => {
  open('/settings', { 'GET /auth/me': loggedIn, 'POST /auth/logout': apiError(500, 'SERVER_ERROR') })
  await heading('Settings')
  press('Log out')
  expect((await screen.findByRole('alert')).textContent).toContain('still logged in')
  expect(screen.getByRole('heading', { name: 'Settings' })).toBeTruthy()
})
