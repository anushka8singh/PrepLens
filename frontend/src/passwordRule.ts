export const PASSWORD_RULE = 'At least 8 characters.'

/** The same rule as the backend. */
export function checkPassword(password: string): string | undefined {
  if (password.length < 8) return 'Use at least 8 characters.'
  if (password.length > 128) return 'Use at most 128 characters.'
  return undefined
}
