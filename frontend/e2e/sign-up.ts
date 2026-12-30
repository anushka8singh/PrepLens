import type { Page } from '@playwright/test'

/** Makes an account from the landing page. The dashboard opens after it. */
export async function signUp(page: Page, username: string) {
  await page.goto('/')
  await page.getByRole('link', { name: 'Create an account' }).click()
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Email').fill(`${username}@example.com`)
  await page.getByLabel('Password').fill('a made-up password')
  await page.getByRole('button', { name: 'Sign up' }).click()
}
