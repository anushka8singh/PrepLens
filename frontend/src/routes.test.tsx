import { useQuery } from '@tanstack/react-query'
import { fireEvent, screen } from '@testing-library/react'

import { api } from './api/client'
import { RequireLogin } from './components/RequireLogin'
import { apiError, heading, json, loggedIn, notLoggedIn, open } from './test-app'

const asUser = {
  'GET /auth/me': loggedIn,
  'GET /sessions': json([]),
  'GET /resumes': json([]),
  'GET /resumes/7': apiError(500, 'SERVER_ERROR'),
  'GET /repos': json([]),
  'GET /repos/7': apiError(500, 'SERVER_ERROR'),
  'GET /sessions/7': apiError(500, 'SERVER_ERROR'),
}
const asGuest = { 'GET /auth/me': notLoggedIn }

const PRIVATE = [
  ['/dashboard', 'Start an interview'],
  ['/new/resume', 'Upload your resume'],
  ['/new/project', 'Add your project'],
  ['/new/resume/7/confirm', 'Check your details'],
  ['/new/project/7/confirm', 'Check your project'],
  ['/interview/7', 'Interview'],
  ['/interview/7/report', 'Your report'],
  ['/settings', 'Settings'],
]

test.each(PRIVATE)('%s shows the login page without a login', async (path) => {
  const { router, sent } = open(path, asGuest)

  await heading('Log in')
  expect(router.state.location.pathname).toBe('/login')
  expect(router.state.location.state).toEqual({ from: path })
  expect(sent('GET /auth/me')).toHaveLength(1)
})

test.each(PRIVATE)('%s opens for a logged-in user', async (path, title) => {
  open(path, asUser)
  await heading(title)
})

test.each([
  ['/', 'Practise the interview your resume will get you'],
  ['/signup', 'Create your account'],
  ['/login', 'Log in'],
  ['/forgot-password', 'Forgot password'],
  ['/reset-password', 'Set a new password'],
  ['/no-such-page', 'Page not found'],
])('%s opens for everyone', async (path, title) => {
  open(path, asGuest)
  await heading(title)
})

test('a server problem shows a retry, not the login page', async () => {
  const answers = { 'GET /auth/me': () => new Response(null, { status: 502 }) }
  const { router } = open('/settings', answers)

  const retry = await screen.findByRole('button', { name: 'Try again' })
  expect(router.state.location.pathname).toBe('/settings')

  answers['GET /auth/me'] = loggedIn
  fireEvent.click(retry)
  await heading('Settings')
})

test('a login that ends while the app is open leads to the login page', async () => {
  function Sessions() {
    useQuery({ queryKey: ['sessions'], queryFn: () => api.get('/sessions') })
    return <h1>Private</h1>
  }
  open('/private', { 'GET /auth/me': loggedIn, 'GET /sessions': notLoggedIn }, [
    { element: <RequireLogin />, children: [{ path: '/private', element: <Sessions /> }] },
    { path: '/login', element: <h1>Log in</h1> },
  ])
  await heading('Log in')
})

test('a new screen moves the keyboard focus to its content', async () => {
  open('/dashboard', asUser)
  await heading('Start an interview')
  expect(document.activeElement).toBe(document.body)

  fireEvent.click(screen.getByRole('link', { name: 'Settings' }))
  await heading('Settings')
  expect(document.activeElement).toBe(screen.getByRole('main'))
})
