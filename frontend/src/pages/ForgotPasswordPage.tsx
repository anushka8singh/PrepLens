import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { forgotPassword } from '../api/auth'
import { AuthForm } from '../components/AuthForm'
import { Input } from '../components/Input'
import { StatusMessage } from '../components/StatusMessage'

export function ForgotPasswordPage() {
  const send = useMutation({ mutationFn: forgotPassword })
  const [errors, setErrors] = useState<{ email?: string }>({})

  function submit(values: FormData) {
    const email = String(values.get('email')).trim()
    const isEmail = /^\S+@\S+\.\S+$/.test(email)
    setErrors(isEmail ? {} : { email: 'Enter the email address of your account.' })
    send.reset()
    if (isEmail) send.mutate(email)
  }

  return (
    <AuthForm
      title="Forgot password"
      submitText={send.isSuccess ? 'Send it again' : 'Send me a link'}
      busyText="Sending..."
      busy={send.isPending}
      failure={errors}
      formError={send.error?.message}
      onSubmit={submit}
      footer={
        <>
          Remember it again?{' '}
          <Link to="/login" className="text-accent underline">
            Log in
          </Link>
        </>
      }
    >
      <Input
        label="Email"
        name="email"
        type="email"
        autoComplete="email"
        hint="We will send you a link to set a new password."
        error={errors.email}
      />
      {send.isSuccess && (
        // The same words for everyone: this must not show who has an account.
        <StatusMessage tone="success">
          If {send.variables} belongs to an account, a link is on its way. It works for 30
          minutes. Nothing after a few minutes? Look in your spam folder.
        </StatusMessage>
      )}
    </AuthForm>
  )
}
