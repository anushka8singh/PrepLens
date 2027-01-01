import { useState } from 'react'
import { Link, useLocation } from 'react-router'

import { AuthForm } from '../components/AuthForm'
import { Input } from '../components/Input'
import { StatusMessage } from '../components/StatusMessage'
import { useLogin } from '../hooks/useAuthActions'

type Errors = { username?: string; password?: string }

export function LoginPage() {
  const { state } = useLocation()
  const login = useLogin()
  const [errors, setErrors] = useState<Errors>({})

  function submit(values: FormData) {
    const username = String(values.get('username')).trim()
    const password = String(values.get('password'))
    const found: Errors = {}
    if (!username) found.username = 'Enter your username.'
    if (!password) found.password = 'Enter your password.'

    setErrors(found)
    login.reset()
    if (Object.keys(found).length === 0) login.mutate({ username, password })
  }

  return (
    <AuthForm
      title="Log in"
      submitText="Log in"
      busyText="Logging in..."
      busy={login.isPending}
      failure={errors}
      formError={login.error?.message}
      onSubmit={submit}
      footer={
        <>
          New here?{' '}
          <Link to="/signup" state={state} className="text-accent underline">
            Create an account
          </Link>
        </>
      }
    >
      {state?.passwordChanged && (
        <StatusMessage tone="success">
          Your password is changed. Log in with the new one.
        </StatusMessage>
      )}
      <Input
        label="Username"
        name="username"
        autoComplete="username"
        autoCapitalize="none"
        spellCheck={false}
        error={errors.username}
      />
      <Input
        label="Password"
        name="password"
        type="password"
        autoComplete="current-password"
        error={errors.password}
      />
      <Link to="/forgot-password" className="self-start text-accent underline">
        Forgot your password?
      </Link>
    </AuthForm>
  )
}
