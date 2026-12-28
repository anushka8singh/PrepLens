import { useEffect, useRef, useState } from 'react'

// TypeScript does not know this API yet. These are only the parts used here.
type ResultEvent = {
  resultIndex: number
  results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }>
}
type Recognition = {
  lang: string
  continuous: boolean
  interimResults: boolean
  onstart: () => void
  onresult: (event: ResultEvent) => void
  onerror: (event: { error: string }) => void
  onend: () => void
  start: () => void
  stop: () => void
  abort: () => void
}
type SpeechWindow = {
  SpeechRecognition?: new () => Recognition
  webkitSpeechRecognition?: new () => Recognition
}

const findRecognition = () => {
  const { SpeechRecognition, webkitSpeechRecognition } = window as SpeechWindow
  return SpeechRecognition ?? webkitSpeechRecognition
}

export type SpeechLanguage = 'en-IN' | 'hi-IN'
export type SpeechProblem = 'denied' | 'no-microphone' | 'no-speech' | 'network' | 'failed'
export type SpeechStatus = 'off' | 'starting' | 'listening' | 'stopping'

const problems: Record<string, SpeechProblem> = {
  'not-allowed': 'denied',
  'service-not-allowed': 'denied',
  'audio-capture': 'no-microphone',
  network: 'network',
  'language-not-supported': 'failed',
  'bad-grammar': 'failed',
}

/** The browser gives up after some seconds of silence. Start again this often. */
const MAX_SILENT_RUNS = 3

/** One press of Record. It can need several runs of the browser's recognition. */
type Recording = {
  recognition?: Recognition
  interim: string
  heard: boolean
  silentRuns: number
  stopping: boolean
  problem?: SpeechProblem
}

/**
 * Turns speech into text with the browser. `onText` gets each finished piece.
 * `interim` is what the browser hears right now and may still change.
 */
export function useSpeechToText(lang: SpeechLanguage, onText: (text: string) => void) {
  const [status, setStatus] = useState<SpeechStatus>('off')
  const [interim, setInterim] = useState('')
  const [problem, setProblem] = useState<SpeechProblem>()
  // Events of a recording that is no longer in here are ignored.
  const current = useRef<Recording | undefined>(undefined)
  const sendText = useRef(onText)
  useEffect(() => {
    sendText.current = onText
  })

  function showInterim(recording: Recording, text: string) {
    recording.interim = text
    setInterim(text)
  }

  /** Ends the recording now. Returns words that were heard but not finished yet. */
  function finish(): string {
    const recording = current.current
    current.current = undefined
    recording?.recognition?.abort()
    setStatus('off')
    setInterim('')
    return recording?.interim ?? ''
  }

  function run(recording: Recording) {
    const Recognition = findRecognition()!
    const recognition = new Recognition()
    recording.recognition = recognition
    recording.heard = false
    recognition.lang = lang
    recognition.interimResults = true
    // Chrome on Android repeats old words in continuous mode. There, each run
    // hears one sentence and the next run starts by itself.
    recognition.continuous = !/Android/i.test(navigator.userAgent)

    const isCurrent = () => current.current === recording && recording.recognition === recognition

    recognition.onstart = () => {
      if (isCurrent() && !recording.stopping) setStatus('listening')
    }
    recognition.onresult = ({ resultIndex, results }) => {
      if (!isCurrent()) return
      recording.heard = true
      let unfinished = ''
      for (let index = resultIndex; index < results.length; index++) {
        const { transcript } = results[index][0]
        if (results[index].isFinal) sendText.current(transcript)
        else unfinished += transcript
      }
      showInterim(recording, unfinished)
    }
    recognition.onerror = ({ error }) => {
      // Silence and interruptions are not listed: onend decides about them.
      if (isCurrent()) recording.problem ??= problems[error]
    }
    recognition.onend = () => {
      if (!isCurrent()) return
      // Not every browser finishes the last words before it stops.
      if (recording.interim) sendText.current(recording.interim)
      showInterim(recording, '')

      recording.silentRuns = recording.heard ? 0 : recording.silentRuns + 1
      if (!recording.problem && !recording.stopping) {
        if (recording.silentRuns < MAX_SILENT_RUNS) return run(recording)
        recording.problem = 'no-speech'
      }
      finish()
      setProblem(recording.problem)
    }

    try {
      recognition.start()
    } catch {
      finish()
      setProblem('failed')
    }
  }

  function start() {
    finish()
    setProblem(undefined)
    setStatus('starting')
    const recording = { interim: '', heard: false, silentRuns: 0, stopping: false }
    current.current = recording
    run(recording)
  }

  /** Ends the recording after the browser has finished the last words. */
  function stop() {
    const recording = current.current
    if (!recording || recording.stopping) return
    recording.stopping = true
    setStatus('stopping')
    recording.recognition?.stop()
  }

  useEffect(
    () => () => {
      const recording = current.current
      current.current = undefined
      recording?.recognition?.abort()
    },
    [],
  )

  return { supported: !!findRecognition(), status, interim, problem, start, stop, finish }
}
