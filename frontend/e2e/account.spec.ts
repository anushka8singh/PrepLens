import { expect, test, type Page } from '@playwright/test'

import { signUp } from './sign-up'

async function logIn(page: Page, username: string, password: string) {
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Log in' }).click()
}

test('a reset link works once and ends old logins, and an account can be deleted', async ({
  page,
  browser,
}) => {
  await signUp(page, 'meera')
  await expect(page.getByRole('heading', { name: 'Start an interview' })).toBeVisible()

  // On another computer, without a login.
  const other = await (await browser.newContext()).newPage()
  await other.goto('/login')
  await other.getByRole('link', { name: 'Forgot your password?' }).click()
  await other.getByLabel('Email').fill('meera@example.com')
  await other.getByRole('button', { name: 'Send me a link' }).click()
  await expect(other.getByText('a link is on its way')).toBeVisible()

  let link = ''
  await expect(async () => {
    const emails: { to: string; text: string }[] = await (
      await other.request.get('/api/test/emails')
    ).json()
    const mine = emails.find(({ to }) => to === 'meera@example.com')
    link = /http\S+#token=\S+/.exec(mine?.text ?? '')?.[0] ?? ''
    expect(link).not.toBe('')
  }).toPass({ timeout: 10_000 })

  await other.goto(link)
  await other.getByLabel('New password').fill('another password')
  await other.getByRole('button', { name: 'Save new password' }).click()
  await expect(other.getByText('Your password is changed.')).toBeVisible()
  await logIn(other, 'meera', 'another password')
  await expect(other.getByRole('heading', { name: 'Start an interview' })).toBeVisible()

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Log in' })).toBeVisible()
  await page.goto(link)
  await page.getByLabel('New password').fill('a third password')
  await page.getByRole('button', { name: 'Save new password' }).click()
  await expect(page.getByText('This link does not work any more.')).toBeVisible()

  await other.getByRole('link', { name: 'Settings' }).click()
  await other.getByRole('button', { name: 'Delete my account' }).click()
  await other.getByLabel('Your username, to confirm').fill('meera')
  await other.getByRole('button', { name: 'Delete everything' }).click()
  await expect(other.getByRole('link', { name: 'Create an account' })).toBeVisible()
  await other.goto('/login')
  await logIn(other, 'meera', 'another password')
  await expect(other.getByText('Username or password is incorrect.')).toBeVisible()
})
