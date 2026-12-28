import { act, fireEvent, render, screen } from '@testing-library/react'

import { ListenButton } from '../components/ListenButton'
import { splitSentences, useSpeakQuestion } from './useSpeakQuestion'

class FakeUtterance {
  lang = ''
  onend = () => {}
  onerror = () => {}
  text: string
  constructor(text: string) {
    this.text = text
  }
}

/** Records what is spoken. Like a browser, it reports the end of a stop later. */
function fakeSpeech() {
  const speech = {
    playing: [] as FakeUtterance[],
    speak: (part: FakeUtterance) => speech.playing.push(part),
    cancel: vi.fn(() => {
      speech.playing = []
    }),
  }
  vi.stubGlobal('speechSynthesis', speech)
  vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance)
  return speech
}

function Question({ text }: { text: string }) {
  return <ListenButton speech={useSpeakQuestion(text)} />
}
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const spoken = (speech: ReturnType<typeof fakeSpeech>) => speech.playing.map(({ text }) => text)

test('is hidden when the browser cannot speak', () => {
  render(<Question text="Why?" />)
  expect(screen.queryByRole('button')).toBeNull()
})

test('plays the question and can be stopped', () => {
  const speech = fakeSpeech()
  render(<Question text="You used SQL. Why?" />)
  press('Listen')
  expect(spoken(speech)).toEqual(['You used SQL.', 'Why?'])
  press('Stop')
  expect(spoken(speech)).toEqual([])
  expect(screen.getByRole('button', { name: 'Listen' })).toBeTruthy()
})

test('shows Listen again after the last sentence', () => {
  const speech = fakeSpeech()
  render(<Question text="You used SQL. Why?" />)
  press('Listen')
  act(() => speech.playing[0].onend())
  expect(screen.getByRole('button', { name: 'Stop' })).toBeTruthy()
  act(() => speech.playing[1].onend())
  expect(screen.getByRole('button', { name: 'Listen' })).toBeTruthy()
})

test('a late event of a stopped speech does not stop the new one', () => {
  const speech = fakeSpeech()
  render(<Question text="Why?" />)
  press('Listen')
  const [old] = speech.playing
  press('Stop')
  press('Listen')
  act(() => {
    old.onerror()
    old.onend()
  })
  expect(screen.getByRole('button', { name: 'Stop' })).toBeTruthy()
  expect(screen.queryByRole('alert')).toBeNull()
})

test.each<[string, (view: ReturnType<typeof render>) => void]>([
  ['the question changes', (view) => view.rerender(<Question text="How?" />)],
  ['the screen goes away', (view) => view.unmount()],
  ['the page closes', () => fireEvent(window, new Event('pagehide'))],
])('stops when %s', (_name, happen) => {
  const speech = fakeSpeech()
  const view = render(<Question text="Why?" />)
  press('Listen')
  expect(spoken(speech)).toEqual(['Why?'])
  happen(view)
  expect(spoken(speech)).toEqual([])
  expect(screen.queryByRole('button', { name: 'Stop' })).toBeNull()
})

test('says when the browser fails to speak', () => {
  const speech = fakeSpeech()
  render(<Question text="Why?" />)
  press('Listen')
  act(() => speech.playing[0].onerror())
  expect(screen.getByRole('alert').textContent).toContain('could not read')
  press('Listen')
  expect(screen.queryByRole('alert')).toBeNull()
})

test('does not touch speech it did not start', () => {
  const speech = fakeSpeech()
  render(<Question text="Why?" />).unmount()
  expect(speech.cancel).not.toHaveBeenCalled()
})

test('splits only at the end of a sentence', () => {
  expect(splitSentences('You used Node.js 3.5 here. Why?\n\nExplain! ')).toEqual([
    'You used Node.js 3.5 here.',
    'Why?',
    'Explain!',
  ])
})
