import { useCallback, useEffect, useRef, useState } from 'react'

const supported = () => 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window

/**
 * Reads a question aloud with the browser's own voice. It stops when the text
 * changes, the component goes away or the page closes. Anything else that needs
 * silence, such as a recording, calls `stop` first.
 */
export function useSpeakQuestion(text: string) {
  const [speaking, setSpeaking] = useState(false)
  const [failed, setFailed] = useState(false)
  // The speech that is playing now. Events of an older one are ignored: the
  // browser reports the end of a stopped speech only after a new one began.
  // This also keeps the objects alive, or Chrome may never report the end.
  const current = useRef<SpeechSynthesisUtterance[]>([])

  const stop = useCallback(() => {
    if (current.current.length > 0) window.speechSynthesis.cancel()
    current.current = []
    setSpeaking(false)
  }, [])

  function play() {
    stop()
    // Another tab or an older page may still have speech waiting.
    window.speechSynthesis.cancel()

    const parts = splitSentences(text).map((sentence) => {
      const part = new SpeechSynthesisUtterance(sentence)
      part.lang = 'en-US'
      return part
    })
    if (parts.length === 0) return
    const isCurrent = () => current.current === parts
    parts[parts.length - 1].onend = () => {
      if (isCurrent()) stop()
    }
    for (const part of parts) {
      part.onerror = () => {
        if (!isCurrent()) return
        stop()
        setFailed(true)
      }
    }

    current.current = parts
    setFailed(false)
    setSpeaking(true)
    parts.forEach((part) => window.speechSynthesis.speak(part))
  }

  useEffect(() => {
    // Some browsers go on speaking after the page is closed or refreshed.
    window.addEventListener('pagehide', stop)
    return () => {
      window.removeEventListener('pagehide', stop)
      stop()
    }
  }, [text, stop])

  return { supported: supported(), speaking, failed, play, stop }
}

/** Chrome can cut off one long speech after about 15 seconds, so speak in sentences. */
export function splitSentences(text: string): string[] {
  return text
    .split(/(?<=[.?!])\s+|\n+/)
    .map((sentence) => sentence.trim())
    .filter(Boolean)
}
