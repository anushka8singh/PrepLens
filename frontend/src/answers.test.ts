import type { Answer } from './api/questions'
import { addSpeech, editByHand, NO_ANSWER } from './answers'

const answer = (text: string, input_mode: Answer['input_mode']): Answer => ({ text, input_mode })

test('speech is added after the old text and never replaces it', () => {
  expect(addSpeech(NO_ANSWER, ' hello ')).toEqual(answer('hello', 'voice'))
  expect(addSpeech(answer('hello', 'voice'), 'again')).toEqual(answer('hello again', 'voice'))
  expect(addSpeech(answer('Typed\n', 'typed'), 'spoken')).toEqual(answer('Typed\nspoken', 'mixed'))
  expect(addSpeech(answer('Typed', 'typed'), '  ')).toEqual(answer('Typed', 'typed'))
})

test('editing by hand keeps track of the mode', () => {
  expect(editByHand(NO_ANSWER, 'a')).toEqual(answer('a', 'typed'))
  expect(editByHand(answer('spoken', 'voice'), 'spoken!')).toEqual(answer('spoken!', 'mixed'))
  expect(editByHand(answer('both', 'mixed'), 'bot')).toEqual(answer('bot', 'mixed'))
})

test('an emptied box starts again', () => {
  const empty = editByHand(answer('spoken', 'voice'), '')
  expect(addSpeech(empty, 'new')).toEqual(answer('new', 'voice'))
  expect(editByHand(answer('', 'mixed'), 'new')).toEqual(answer('new', 'typed'))
})
