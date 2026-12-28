import { useState } from 'react'
import { Link, useLocation } from 'react-router'

import type { SignupData } from '../api/auth'
import { ApiError } from '../api/client'
import { AuthForm } from '../components/AuthForm'
import { Input } from '../components/Input'
import { useSignup } from '../hooks/useAuthActions'

type Field = keyof SignupData
type Errors = Partial<Record<Field, string>>

const USERNAME_RULE = '3 to 30 letters, numbers or underscores.'
const PASSWORD_RULE = 'At least 8 characters.'

/** The same rules as the backend, so most mistakes show without a request. */
function check({ username, email, password }: SignupData): Errors {
  const errors: Errors = {}
  if (!/^[A-Za-z0-9_]{3,30}$/.test(username)) errors.username = `Use ${USERNAME_RULE}`
  if (!/^\S+@\S+\.\S+$/.test(email)) {
    errors.email = 'Enter an email address, such as name@example.com.'
  }
  if (password.length < 8) errors.password = 'Use at least 8 characters.'
  if (password.length > 128) errors.password = 'Use at most 128 characters.'
  return errors
}

/** The form field a backend error belongs to, if any. */
function fieldOf(error: Error): Field | undefined {
  if (!(error instanceof ApiError)) return undefined
  if (error.code === 'USERNAME_TAKEN') return 'username'
  if (error.code === 'EMAIL_TAKEN') return 'email'
  return (['username', 'email', 'password'] as const).find((name) => name === error.field)
}

export function SignupPage() {
  const { state } = useLocation()
  const signup = useSignup()
  const [errors, setErrors] = useState<Errors>({})

  function submit(values: FormData) {
    const data = {
      username: String(values.get('username')).trim(),
      email: String(values.get('email')).trim(),
      password: String(values.get('password')),
    }
    const found = check(data)

    setErrors(found)
    signup.reset()
    if (Object.keys(found).length > 0) return
    signup.mutate(data, {
      onError: (error) => {
        const field = fieldOf(error)
        if (field) setErrors({ [field]: error.message })
      },
    })
  }

  return (
    <AuthForm
      title="Create your account"
      submitText="Sign up"
      busyText="Creating your account..."
      busy={signup.isPending}
      failure={errors}
      formError={signup.error && !fieldOf(signup.error) ? signup.error.message : undefined}
      onSubmit={submit}
      footer={
        <>
          Already have an account?{' '}
          <Link to="/login" state={state} className="text-accent underline">
            Log in
          </Link>
        </>
      }
    >
      <Input
        label="Username"
        name="username"
        autoComplete="username"
        autoCapitalize="none"
        spellCheck={false}
        hint={USERNAME_RULE}
        error={errors.username}
      />
      <Input
        label="Email"
        name="email"
        type="email"
        autoComplete="email"
        error={errors.email}
      />
      <Input
        label="Password"
        name="password"
        type="password"
        autoComplete="new-password"
        hint={PASSWORD_RULE}
        error={errors.password}
      />
    </AuthForm>
  )
}
