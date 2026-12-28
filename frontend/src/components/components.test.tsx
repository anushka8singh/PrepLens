import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'

import { Button } from './Button'
import { Input } from './Input'
import { Progress } from './Progress'
import { StatusMessage } from './StatusMessage'

test('a button does not submit a form unless asked to', () => {
  render(
    <>
      <Button>Previous</Button>
      <Button type="submit">Log in</Button>
    </>,
  )
  expect(screen.getByRole('button', { name: 'Previous' })).toHaveProperty('type', 'button')
  expect(screen.getByRole('button', { name: 'Log in' })).toHaveProperty('type', 'submit')
})

test('an input is linked to its label and its error', () => {
  render(<Input label="Password" type="password" hint="8 or more" error="Too short" />)

  const input = screen.getByLabelText('Password')
  const note = document.getElementById(input.getAttribute('aria-describedby')!)
  expect(input.getAttribute('aria-invalid')).toBe('true')
  expect(note?.textContent).toBe('Too short')
})

test('an input without an error is not marked as invalid', () => {
  render(<Input label="Username" hint="3 to 30 letters" />)
  expect(screen.getByLabelText('Username').hasAttribute('aria-invalid')).toBe(false)
  expect(screen.getByText('3 to 30 letters')).toBeTruthy()
})

test('only errors interrupt a screen reader', () => {
  render(
    <>
      <StatusMessage tone="success">Saved</StatusMessage>
      <StatusMessage tone="error">Failed</StatusMessage>
    </>,
  )
  expect(screen.getByRole('status').textContent).toBe('Saved')
  expect(screen.getByRole('alert').textContent).toBe('Failed')
})

test('progress shows the count as text and as a bar', () => {
  render(<Progress label="Question" value={3} max={6} />)
  expect(screen.getByText('Question 3 / 6')).toBeTruthy()

  const bar = screen.getByRole('progressbar', { name: 'Question' })
  expect(bar.getAttribute('aria-valuenow')).toBe('3')
  expect((bar.firstElementChild as HTMLElement).style.width).toBe('50%')
})
