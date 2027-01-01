import { useRef, type FormEvent, type ReactNode } from 'react'

import { useFocusInvalid } from '../hooks/useFocusInvalid'
import { AnswerSheet } from './AnswerSheet'
import { Button } from './Button'
import { StatusMessage } from './StatusMessage'

type Props = {
  title: string
  submitText: string
  busyText: string
  busy: boolean
  /** Changes with every failed try, so the first wrong field gets the focus again. */
  failure: unknown
  /** An error that belongs to no single field. */
  formError?: string
  onSubmit: (values: FormData) => void
  children: ReactNode
  footer: ReactNode
}

/** The shared frame of the login, signup and password forms. */
export function AuthForm(props: Props) {
  const { title, submitText, busyText, busy, failure, formError, onSubmit, children, footer } = props
  const form = useRef<HTMLFormElement>(null)

  useFocusInvalid(form, failure)

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!busy) onSubmit(new FormData(event.currentTarget))
  }

  return (
    <div className="grid flex-1 lg:grid-cols-[1.1fr_1fr]">
      {/* Only a picture here. The landing page explains it. */}
      <div aria-hidden="true" className="hidden place-items-center bg-accent px-12 py-14 lg:grid">
        <AnswerSheet />
      </div>
      <div className="grid place-items-center bg-surface px-4 py-10 sm:px-6">
        <div className="w-full max-w-md">
          <title>{`${title} | PrepLens`}</title>
          <h1 className="text-4xl font-bold">{title}</h1>
          <form ref={form} noValidate onSubmit={handleSubmit} className="mt-8 flex flex-col gap-5">
            {children}
            {formError && <StatusMessage tone="error">{formError}</StatusMessage>}
            <Button type="submit" disabled={busy}>
              {busy ? busyText : submitText}
            </Button>
          </form>
          <p className="mt-5 text-muted">{footer}</p>
        </div>
      </div>
    </div>
  )
}
