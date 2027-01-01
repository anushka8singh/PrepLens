import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { resetPassword } from '../api/auth'
import { ApiError } from '../api/client'
import { CURRENT_USER_KEY } from '../api/queryClient'
import { AuthForm } from '../components/AuthForm'
import { ButtonLink } from '../components/Button'
import { Card } from '../components/Card'
import { Input } from '../components/Input'
import { StatusMessage } from '../components/StatusMessage'
import { checkPassword, PASSWORD_RULE } from '../passwordRule'

/** The link in the email leads here. The token is after the #, which no server gets to see. */
export function ResetPasswordPage() {
  const token = new URLSearchParams(useLocation().hash.slice(1)).get('token')
  return token ? <NewPasswordForm token={token} /> : <NoToken />
}

function NewPasswordForm({ token }: { token: string }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const [errors, setErrors] = useState<{ password?: string }>({})
  const reset = useMutation({
    mutationFn: resetPassword,
    onSuccess: async () => {
      // All old logins have ended, maybe also the one in this browser.
      await client.invalidateQueries({ queryKey: CURRENT_USER_KEY })
      navigate('/login', { replace: true, state: { passwordChanged: true } })
    },
    onError: (error) => {
      if (error instanceof ApiError && error.field === 'password') {
        setErrors({ password: error.message })
      }
    },
  })

  function submit(values: FormData) {
    const password = String(values.get('password'))
    const problem = checkPassword(password)
    setErrors({ password: problem })
    reset.reset()
    if (!problem) reset.mutate({ token, password })
  }

  return (
    <AuthForm
      title="Set a new password"
      submitText="Save new password"
      busyText="Saving..."
      busy={reset.isPending}
      failure={errors}
      formError={errors.password ? undefined : reset.error?.message}
      onSubmit={submit}
      footer={
        <>
          Link too old?{' '}
          <Link to="/forgot-password" className="text-accent underline">
            Get a new one
          </Link>
        </>
      }
    >
      <Input
        label="New password"
        name="password"
        type="password"
        autoComplete="new-password"
        hint={`${PASSWORD_RULE} You will be logged out everywhere.`}
        error={errors.password}
      />
    </AuthForm>
  )
}

function NoToken() {
  return (
    <div className="mx-auto w-full max-w-xl px-4 py-10">
      <Card className="flex flex-col items-start gap-5">
        <title>Set a new password | PrepLens</title>
        <h1 className="text-3xl font-bold">Set a new password</h1>
        <StatusMessage tone="error">
          This link is not complete. Open it from the email again, or get a new one.
        </StatusMessage>
        <ButtonLink to="/forgot-password">Get a new link</ButtonLink>
      </Card>
    </div>
  )
}
