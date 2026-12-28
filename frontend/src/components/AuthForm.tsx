import { useEffect, useRef, type FormEvent, type ReactNode } from 'react'

import { Button } from './Button'
import { Card } from './Card'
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

/** The shared frame of the login and signup forms. */
export function AuthForm(props: Props) {
  const { title, submitText, busyText, busy, failure, formError, onSubmit, children, footer } = props
  const form = useRef<HTMLFormElement>(null)

  useEffect(() => {
    if (failure) form.current?.querySelector<HTMLInputElement>('[aria-invalid]')?.focus()
  }, [failure])

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!busy) onSubmit(new FormData(event.currentTarget))
  }

  return (
    <Card className="mx-auto max-w-md">
      <title>{`${title} | PrepLens`}</title>
      <h1 className="text-2xl font-semibold">{title}</h1>
      <form ref={form} noValidate onSubmit={handleSubmit} className="mt-6 flex flex-col gap-5">
        {children}
        {formError && <StatusMessage tone="error">{formError}</StatusMessage>}
        <Button type="submit" disabled={busy}>
          {busy ? busyText : submitText}
        </Button>
      </form>
      <p className="mt-5 text-muted">{footer}</p>
    </Card>
  )
}
