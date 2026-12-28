import { act, renderHook } from '@testing-library/react'

import { FakeRecognition, fakeRecognition } from '../test-speech'
import { useSpeechToText } from './useSpeechToText'

function setup() {
  const onText = vi.fn()
  const hook = renderHook(() => useSpeechToText('hi-IN', onText))
  return { ...hook, onText, texts: () => onText.mock.calls.map(([text]) => text) }
}

function record() {
  const all = setup()
  act(() => all.result.current.start())
  FakeRecognition.last.begin()
  return all
}

test('knows when the browser cannot do it', () => {
  expect(setup().result.current.supported).toBe(false)
})

test.each(['SpeechRecognition', 'webkitSpeechRecognition'])('works with %s', (name) => {
  fakeRecognition(name)
  const { result } = setup()
  expect(result.current.supported).toBe(true)
  act(() => result.current.start())
  expect(result.current.status).toBe('starting')
  FakeRecognition.last.begin()
  expect(result.current.status).toBe('listening')
  expect(FakeRecognition.last).toMatchObject({
    lang: 'hi-IN',
    continuous: true,
    interimResults: true,
  })
})

test('shows live text and passes on each finished piece once', () => {
  fakeRecognition()
  const { result, texts } = record()
  FakeRecognition.last.hear('I us', false)
  expect(result.current.interim).toBe('I us')
  expect(texts()).toEqual([])
  FakeRecognition.last.hear('I used SQL')
  expect(result.current.interim).toBe('')
  FakeRecognition.last.hear(' and Redis')
  expect(texts()).toEqual(['I used SQL', ' and Redis'])
})

test('goes on after a pause until Stop, and waits for the last words', () => {
  fakeRecognition()
  const { result, texts } = record()
  FakeRecognition.last.hear('one')
  FakeRecognition.last.end() // The browser stops after a pause.
  expect(FakeRecognition.all).toHaveLength(2)
  expect(result.current.status).toBe('listening')

  act(() => result.current.stop())
  expect(result.current.status).toBe('stopping')
  expect(FakeRecognition.last.stop).toHaveBeenCalled()
  FakeRecognition.last.hear('two')
  FakeRecognition.last.end()
  expect(texts()).toEqual(['one', 'two'])
  expect(result.current.status).toBe('off')
  expect(FakeRecognition.all).toHaveLength(2)
})

test('keeps words the browser never finished', () => {
  fakeRecognition()
  const { result, texts } = record()
  FakeRecognition.last.hear('almost done', false)
  act(() => result.current.stop())
  FakeRecognition.last.end()
  expect(texts()).toEqual(['almost done'])
})

test('finish ends at once, returns the open words and ignores later events', () => {
  fakeRecognition()
  const { result, texts } = record()
  const run = FakeRecognition.last
  run.hear('last words', false)
  let words = ''
  act(() => {
    words = result.current.finish()
  })
  expect(words).toBe('last words')
  expect(run.abort).toHaveBeenCalled()
  run.hear('last words')
  run.fail('aborted')
  expect(texts()).toEqual([])
  expect(result.current).toMatchObject({ status: 'off', problem: undefined })
  expect(FakeRecognition.all).toHaveLength(1)
})

test('gives up after some silence, but not when words come in between', () => {
  fakeRecognition()
  const { result } = record()
  FakeRecognition.last.fail('no-speech')
  FakeRecognition.last.fail('no-speech')
  FakeRecognition.last.hear('hello')
  FakeRecognition.last.end()
  FakeRecognition.last.fail('no-speech')
  FakeRecognition.last.fail('no-speech')
  expect(result.current).toMatchObject({ status: 'listening', problem: undefined })
  FakeRecognition.last.fail('no-speech')
  expect(result.current).toMatchObject({ status: 'off', problem: 'no-speech' })
})

test.each([
  ['not-allowed', 'denied'],
  ['service-not-allowed', 'denied'],
  ['audio-capture', 'no-microphone'],
  ['network', 'network'],
  ['language-not-supported', 'failed'],
])('stops on %s', (error, problem) => {
  fakeRecognition()
  const { result } = record()
  FakeRecognition.last.fail(error)
  expect(result.current).toMatchObject({ status: 'off', problem })
  expect(FakeRecognition.all).toHaveLength(1)

  act(() => result.current.start())
  expect(result.current).toMatchObject({ status: 'starting', problem: undefined })
})

test('turns the microphone off when the screen goes away', () => {
  fakeRecognition()
  const { unmount } = record()
  unmount()
  expect(FakeRecognition.last.abort).toHaveBeenCalled()
  FakeRecognition.last.end()
  expect(FakeRecognition.all).toHaveLength(1)
})

test('hears one sentence per run on Android', () => {
  fakeRecognition()
  const agent = vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue('Chrome Android 16')
  record()
  expect(FakeRecognition.last.continuous).toBe(false)
  agent.mockRestore()
})
