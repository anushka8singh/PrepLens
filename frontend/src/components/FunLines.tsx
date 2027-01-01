import { useEffect, useState } from 'react'

const LINES = [
  'Good time to sit up straight. Interviewers can hear a slouch.',
  'Take a sip of water. Future you will say thanks.',
  '“It works on my machine” is not a full answer. Nice try, though.',
  'Practise saying “That’s a great question”. It buys you four seconds.',
  'Nobody remembers every Big O. Smile and start with the simple case.',
  'Your only weakness is not “working too hard”. We both know that.',
  'Deep breath in. Deep breath out. No semicolons missing.',
  'Somewhere, a rubber duck is very proud of you.',
  'Saying “I don’t know, but here is how I would find out” is a superpower.',
  'Close the other 37 tabs. You know which ones.',
  'You wrote it at 2 am. Today you get to explain it at a normal hour.',
  'Warm up your voice. Or your typing fingers. We don’t judge.',
]
const SECONDS = 6

/** A friendly line that changes while the user waits. Never says what the app is doing. */
export function FunLines() {
  const [index, setIndex] = useState(() => Math.floor(Math.random() * LINES.length))

  useEffect(() => {
    const timer = setInterval(() => setIndex((now) => (now + 1) % LINES.length), SECONDS * 1000)
    return () => clearInterval(timer)
  }, [])

  // Room for three lines, so the page does not jump when the text changes.
  return <p className="min-h-[5.25rem] max-w-prose text-lg leading-7">{LINES[index]}</p>
}
