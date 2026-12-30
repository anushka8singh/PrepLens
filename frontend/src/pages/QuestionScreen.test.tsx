import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'

import { MAX_ANSWER } from '../answers'
import { apiError, heading, json, loggedIn, noContent, open, type Answers } from '../test-app'
import { FakeRecognition, fakeRecognition } from '../test-speech'

const TOTAL = 3
const offline = () => Promise.reject(new TypeError('Failed to fetch'))

/** A small backend that follows the same rules as the real one. */
function backend(saved: (string | null)[] = [null, null, null]) {
  let seen = saved.findIndex((text) => text === null)
  if (seen === -1) seen = TOTAL
  let status = 'in_progress'
  const question = (n: number) => ({
    id: `q${n}`,
    topic: 'cs_fundamentals',
    text: `Question text ${n}`,
    code: null,
  })
  const answers: Answers = {
    'GET /auth/me': loggedIn,
    'GET /sessions': json([]),
    'GET /sessions/s1': () =>
      Response.json({ id: 's1', type: 'resume', status, question_count: TOTAL, answered: 0 }),
    'GET /sessions/s1/next': () => {
      const index = saved.indexOf(null)
      if (index === -1) return Response.json({ done: true, total: TOTAL })
      seen = Math.max(seen, index + 1)
      const position = index + 1
      return Response.json({ done: false, total: TOTAL, position, question: question(position) })
    },
    'POST /sessions/s1/submit': () => {
      status = 'grading'
      return Response.json({ id: 's1', status }, { status: 202 })
    },
  }
  for (let n = 1; n <= TOTAL; n++) {
    answers[`GET /sessions/s1/questions/${n}`] = () => {
      if (n > seen) return apiError(404, 'QUESTION_NOT_FOUND')()
      const text = saved[n - 1]
      return Response.json({
        position: n,
        total: TOTAL,
        question: question(n),
        answer: text === null ? null : { text, input_mode: 'typed' },
      })
    }
    answers[`PUT /sessions/s1/answers/q${n}`] = (body) => {
      saved[n - 1] = body.text
      return Response.json(body)
    }
  }
  const start = (path = '/interview/s1') => open(path, answers)
  return { answers, saved, start }
}

const box = () => screen.getByLabelText<HTMLTextAreaElement>('Your answer')
const type = (value: string) => fireEvent.change(box(), { target: { value } })
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const state = (text: string) =>
  waitFor(() => expect(screen.getByRole('status').textContent).toBe(text))

beforeEach(() => sessionStorage.clear())

test('shows the code of a project question as text, with its file and lines', async () => {
  const { answers, start } = backend()
  const next = answers['GET /sessions/s1/next']
  const code = 'def page():\n\n    return "<img src=x onerror=alert(1)>"'
  answers['GET /sessions/s1/next'] = async () => {
    const body = await (await next()).json()
    const place = { code, file: 'app/page.py', start_line: 12, end_line: 14 }
    return Response.json({ ...body, question: { ...body.question, ...place } })
  }
  start()
  const block = await screen.findByRole('region', { name: 'Code from app/page.py' })
  expect(block.textContent).toBe(`${code}\n`)
  expect(document.querySelector('img')).toBeNull()
  expect(screen.getByRole('figure').textContent).toContain('app/page.py, lines 12 to 14')
  const numbers = [...block.querySelectorAll('[data-line]')].map((line) => line.getAttribute('data-line'))
  expect(numbers).toEqual(['12', '13', '14'])
})

test('Next saves the answer and opens the next question', async () => {
  const { answers, saved, start } = backend()
  const key = 'PUT /sessions/s1/answers/q1'
  const save = answers[key]
  let finish = () => {}
  answers[key] = (body) =>
    new Promise((resolve) => (finish = () => resolve(save(body))))
  const { sent } = start()
  await heading('Question text 1')
  expect(screen.getByText('Question 1 / 3')).toBeTruthy()
  expect(screen.getByText('Topic: CS fundamentals')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Previous' })).toBeNull()
  expect(screen.queryByRole('figure')).toBeNull() // no code in a resume interview

  type('First')
  await state('Not saved yet')
  press('Next')
  await state('Saving...')
  expect(box().readOnly).toBe(true)
  await waitFor(() => expect(sent(key)).toHaveLength(1))
  finish()
  const title = await heading('Question text 2')
  expect(document.activeElement).toBe(title)
  expect(box().value).toBe('')
  expect(sent(key)).toEqual([{ text: 'First', input_mode: 'typed' }])
  expect(saved).toEqual(['First', null, null])
})

test('Previous saves too, and shows the old answer as saved', async () => {
  const { saved, start } = backend(['First', null, null])
  start()
  await heading('Question text 2')
  type('Second')
  press('Previous')
  await heading('Question text 1')
  expect(box().value).toBe('First')
  await state('Saved')
  expect(saved).toEqual(['First', 'Second', null])
})

test('Previous does not save a question without an answer, Next does', async () => {
  const { saved, start } = backend(['First', null, null])
  const { sent } = start()
  await heading('Question text 2')
  press('Previous')
  await heading('Question text 1')
  press('Next')
  await heading('Question text 2')
  expect(saved).toEqual(['First', null, null])
  expect(sent('PUT /sessions/s1/answers/q1')).toEqual([]) // not changed
  press('Next')
  await heading('Question text 3')
  expect(saved).toEqual(['First', '', null])
})

test('a refresh opens the same question with its answer', async () => {
  const { start } = backend(['First', 'Second', null])
  const { router } = start()
  await heading('Question text 3')
  press('Previous')
  await heading('Question text 2')
  const { pathname, search } = router.state.location

  cleanup()
  start(pathname + search)
  await heading('Question text 2')
  expect(box().value).toBe('Second')
})

test.each(['?q=3', '?q=0', '?q=abc'])('%s cannot open an unseen question', async (search) => {
  const { start } = backend()
  start(`/interview/s1${search}`)
  await heading('Question text 1')
})

test('text is kept when saving fails, also after a refresh', async () => {
  const { answers, saved, start } = backend()
  start()
  await heading('Question text 1')
  const key = 'PUT /sessions/s1/answers/q1'
  const working = answers[key]
  answers[key] = offline
  type('Long answer')
  press('Next')

  expect((await screen.findByRole('alert')).textContent).toContain('your text is still here')
  await state('Failed to save')
  expect(box().value).toBe('Long answer')

  cleanup()
  start()
  await heading('Question text 1')
  expect(box().value).toBe('Long answer')
  await state('Not saved yet')

  answers[key] = working
  press('Next')
  await heading('Question text 2')
  expect(saved[0]).toBe('Long answer')
  expect(Object.keys(sessionStorage)).toEqual([])
})

test('saving fails at once when the browser is offline', async () => {
  const online = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
  window.dispatchEvent(new Event('offline'))
  const { answers, start } = backend()
  start()
  await heading('Question text 1')
  answers['PUT /sessions/s1/answers/q1'] = offline
  type('Answer')
  press('Next')
  await state('Failed to save')
  online.mockRestore()
  window.dispatchEvent(new Event('online'))
})

test('says when the answer is saved but the next question did not load', async () => {
  const { answers, saved, start } = backend()
  start()
  await heading('Question text 1')
  const next = answers['GET /sessions/s1/next']
  answers['GET /sessions/s1/next'] = offline
  type('First')
  press('Next')
  expect((await screen.findByRole('alert')).textContent).not.toContain('not saved')
  await state('Saved')
  expect(saved[0]).toBe('First')

  answers['GET /sessions/s1/next'] = next
  press('Next')
  await heading('Question text 2')
})

test('an answer that is too long cannot be sent', async () => {
  const { start } = backend()
  start()
  await heading('Question text 1')
  type('😀'.repeat(MAX_ANSWER))
  expect(screen.getByRole('button', { name: 'Next' })).toHaveProperty('disabled', false)
  type('a'.repeat(MAX_ANSWER + 2))
  expect(screen.getByText('Your answer is 2 characters too long.')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Next' })).toHaveProperty('disabled', true)
})

test('Submit saves the last answer and opens the report', async () => {
  const { saved, start } = backend(['First', 'Second', null])
  const { router } = start()
  await heading('Question text 3')
  type('Third')
  press('Submit')
  await heading('Your report')
  expect(router.state.location.pathname).toBe('/interview/s1/report')
  expect(saved).toEqual(['First', 'Second', 'Third'])
})

test('warns about empty answers and goes back to the first one', async () => {
  const { start } = backend(['First', '  ', null])
  const { sent } = start()
  await heading('Question text 3')
  press('Submit')
  await heading('Questions 2 and 3 have no answer')
  expect(sent('POST /sessions/s1/submit')).toEqual([])

  press('Go to question 2')
  await heading('Question text 2')
  type('Second')
  press('Next')
  await heading('Question text 3')
  press('Submit')
  await heading('Question 3 has no answer')
  press('Submit anyway')
  await heading('Your report')
  expect(sent('POST /sessions/s1/submit')).toHaveLength(1)
})

test('Submit also saves a change that was left behind on another question', async () => {
  const { saved, start } = backend(['First', 'Second', 'Third'])
  start('/interview/s1?q=1')
  await heading('Question text 1')
  type('First, but better')
  cleanup() // The user leaves the page and continues later.

  start()
  await heading('Question text 3')
  press('Submit')
  await heading('Your report')
  expect(saved[0]).toBe('First, but better')
})

test('a submit in another tab opens the report', async () => {
  const { answers, start } = backend()
  start()
  await heading('Question text 1')
  answers['PUT /sessions/s1/answers/q1'] = apiError(409, 'ALREADY_SUBMITTED')
  answers['GET /sessions/s1'] = json({ id: 's1', status: 'grading', question_count: 3, answered: 3 })
  type('Too late')
  press('Next')
  await heading('Your report')
})

test('logout removes unsaved text from the browser', async () => {
  const { answers, start } = backend()
  answers['POST /auth/logout'] = noContent
  start()
  await heading('Question text 1')
  type('Private')
  expect(Object.values(sessionStorage).join()).toContain('Private')
  press('Log out')
  await screen.findByRole('link', { name: 'Create an account' })
  expect(Object.keys(sessionStorage)).toEqual([])
})

test.each(['Next', 'Previous', 'Submit'])('%s stops the speech before saving', async (button) => {
  const cancel = vi.fn()
  vi.stubGlobal('speechSynthesis', { speak: vi.fn(), cancel })
  vi.stubGlobal('SpeechSynthesisUtterance', class {})
  const last = button === 'Submit'
  const { answers, start } = backend(['First', last ? 'Second' : null, null])
  // Nothing is answered, so the page is still waiting when we look.
  answers['PUT /sessions/s1/answers/q2'] = () => new Promise(() => {})
  answers['PUT /sessions/s1/answers/q3'] = () => new Promise(() => {})
  start()
  await heading(last ? 'Question text 3' : 'Question text 2')
  type('Answer')
  press('Listen')
  cancel.mockClear()
  press(button)
  expect(cancel).toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Listen' })).toBeTruthy()
})

// Speaking

async function openRecorder(app = backend()) {
  fakeRecognition()
  const { sent } = app.start()
  await heading('Question text 1')
  press('Record')
  return { ...app, sent }
}

test('without speech recognition there is only typing', async () => {
  backend().start()
  await heading('Question text 1')
  expect(screen.queryByRole('button', { name: 'Record' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Type' })).toBeNull()
  expect(box()).toBeTruthy()
})

test('typing and speaking share one box, and the mode is saved', async () => {
  const { sent } = await openRecorder()
  expect(screen.getByText(/send your voice to its own speech service/)).toBeTruthy()
  type('Typed.')
  fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'hi-IN' } })
  press('Start recording')
  FakeRecognition.last.begin()
  expect(FakeRecognition.last.lang).toBe('hi-IN')
  expect(screen.getByText(/^Listening/)).toBeTruthy()

  FakeRecognition.last.hear('Spok', false)
  expect(screen.getByText('Spok')).toBeTruthy()
  expect(box().value).toBe('Typed.')
  FakeRecognition.last.hear('Spoken')
  expect(box().value).toBe('Typed. Spoken')
  press('Stop')
  FakeRecognition.last.end()
  press('Next')
  await heading('Question text 2')
  expect(sent('PUT /sessions/s1/answers/q1')).toEqual([
    { text: 'Typed. Spoken', input_mode: 'mixed' },
  ])
  // The next question opens ready for speaking, but with the microphone off.
  expect(screen.getByRole('button', { name: 'Start recording' })).toBeTruthy()
  expect(FakeRecognition.all).toHaveLength(1)
})

test('Next during a recording keeps the last words', async () => {
  const { sent } = await openRecorder()
  press('Start recording')
  FakeRecognition.last.begin()
  FakeRecognition.last.hear('First part')
  FakeRecognition.last.hear(' and the end', false)
  press('Next')
  await heading('Question text 2')
  expect(FakeRecognition.last.abort).toHaveBeenCalled()
  expect(sent('PUT /sessions/s1/answers/q1')).toEqual([
    { text: 'First part and the end', input_mode: 'voice' },
  ])
})

test('a spoken answer that is not saved is still a spoken one after a refresh', async () => {
  const app = await openRecorder()
  press('Start recording')
  FakeRecognition.last.hear('Spoken')
  cleanup()
  const { sent } = app.start()
  await heading('Question text 1')
  expect(box().value).toBe('Spoken')
  press('Next')
  await heading('Question text 2')
  expect(sent('PUT /sessions/s1/answers/q1')).toEqual([{ text: 'Spoken', input_mode: 'voice' }])
})

test('a blocked microphone leads to typing', async () => {
  const { saved } = await openRecorder()
  press('Start recording')
  FakeRecognition.last.fail('not-allowed')
  expect(screen.getByRole('alert').textContent).toContain('microphone is blocked')
  expect(screen.getByRole('button', { name: 'Type' }).getAttribute('aria-pressed')).toBe('true')
  expect(document.activeElement).toBe(box())
  type('Typed instead')
  press('Next')
  await heading('Question text 2')
  expect(saved[0]).toBe('Typed instead')
})

test('only one of Listen and Record is on', async () => {
  const cancel = vi.fn()
  vi.stubGlobal('speechSynthesis', { speak: vi.fn(), cancel })
  vi.stubGlobal('SpeechSynthesisUtterance', class {})
  await openRecorder()
  press('Listen')
  cancel.mockClear()
  press('Start recording')
  expect(cancel).toHaveBeenCalled()
  const recording = FakeRecognition.last
  press('Listen')
  expect(recording.stop).toHaveBeenCalled()
})
