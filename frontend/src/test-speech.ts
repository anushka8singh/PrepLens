import { act } from '@testing-library/react'

/** A stand-in for the speech recognition of the browser, for tests only. */
export class FakeRecognition {
  static all: FakeRecognition[] = []
  /** The run that was started last. */
  static get last() {
    return FakeRecognition.all[FakeRecognition.all.length - 1]
  }

  lang = ''
  continuous = false
  interimResults = false
  onstart = () => {}
  onresult = (_: unknown) => {}
  onerror = (_: { error: string }) => {}
  onend = () => {}
  start = vi.fn()
  stop = vi.fn()
  abort = vi.fn()
  private results: unknown[] = []

  constructor() {
    FakeRecognition.all.push(this)
  }

  /** The browser hears words. Unfinished ones are replaced by the next call. */
  hear(transcript: string, isFinal = true) {
    const resultIndex = this.results.length
    const result = Object.assign([{ transcript }], { isFinal })
    act(() => this.onresult({ resultIndex, results: [...this.results, result] }))
    if (isFinal) this.results.push(result)
  }
  begin() {
    act(() => this.onstart())
  }
  end() {
    act(() => this.onend())
  }
  fail(error: string) {
    act(() => this.onerror({ error }))
    this.end()
  }
}

export function fakeRecognition(name = 'webkitSpeechRecognition') {
  FakeRecognition.all = []
  vi.stubGlobal(name, FakeRecognition)
}
