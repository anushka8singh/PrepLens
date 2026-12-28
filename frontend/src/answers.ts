import type { Answer } from './api/questions'

export const MAX_ANSWER = 3000

export const NO_ANSWER: Answer = { text: '', input_mode: 'typed' }

/** Counts like the backend: an emoji is one character, not two. */
export const countChars = (text: string) => [...text].length

const isEmpty = ({ text }: Answer) => text.trim() === ''

/** The answer after the user edited the box by hand. */
export function editByHand(answer: Answer, text: string): Answer {
  // An emptied box starts again, so what is added next decides the mode.
  const fresh = isEmpty(answer) || text.trim() === ''
  return { text, input_mode: fresh || answer.input_mode === 'typed' ? 'typed' : 'mixed' }
}

/** The answer after some speech. The old text always stays. */
export function addSpeech(answer: Answer, speech: string): Answer {
  const words = speech.trim()
  if (!words) return answer
  if (isEmpty(answer)) return { text: words, input_mode: 'voice' }
  const space = /\s$/.test(answer.text) ? '' : ' '
  return {
    text: answer.text + space + words,
    input_mode: answer.input_mode === 'voice' ? 'voice' : 'mixed',
  }
}
