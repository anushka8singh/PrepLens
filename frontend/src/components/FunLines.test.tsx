import { act, render } from '@testing-library/react'

import { FunLines } from './FunLines'

afterEach(() => vi.useRealTimers())

test('shows another line after some seconds', () => {
  vi.useFakeTimers()
  const { container } = render(<FunLines />)
  const first = container.textContent
  expect(first).toBeTruthy()
  act(() => vi.advanceTimersByTime(6000))
  expect(container.textContent).toBeTruthy()
  expect(container.textContent).not.toBe(first)
})
