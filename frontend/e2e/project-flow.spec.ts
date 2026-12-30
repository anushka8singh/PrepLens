import { expect, test } from '@playwright/test'

import { signUp } from './sign-up'

// The repo and the answers of the fake LLM are in backend/tests/e2e_server.py.
const ANSWER = 'I used an index, so the search was faster.'
const HTML_IN_CODE = '<img src="x" onerror="window.hacked = true">'

test('a project interview, from the repo link to the report', async ({ page }) => {
  await signUp(page, 'ravi')
  await page.getByRole('link', { name: 'Start a project interview' }).click()

  await page.getByLabel('GitHub link').fill('https://github.com/asha/library')
  await page.getByRole('button', { name: 'Read my code' }).click()
  await expect(page.getByText('We need your permission')).toBeVisible()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Read my code' }).click()

  await expect(page.getByRole('heading', { name: 'Reading your project' })).toBeVisible()
  await expect(page.getByText('asha/library')).toBeVisible()
  await page.reload() // the address keeps the repo
  await expect(page.getByRole('heading', { name: 'Check your project' })).toBeVisible()

  await expect(page.getByLabel('What the project does')).toHaveValue('Lends books.')
  await page.getByLabel('Technologies').fill('Python, FastAPI, SQLite')
  await page.getByRole('radio', { name: '6' }).check()
  await page.getByRole('button', { name: 'Start interview' }).click()

  let sawHtml = false
  for (let n = 1; n <= 6; n++) {
    await expect(page.getByText(`Question ${n} / 6`)).toBeVisible()
    const code = page.getByRole('figure')
    await expect(code).toContainText(/(app|web)\/\w+\.(py|ts), lines \d+ to \d+/)
    if ((await code.textContent())!.includes(HTML_IN_CODE)) sawHtml = true
    await page.getByLabel('Your answer').fill(ANSWER)
    await page.getByRole('button', { name: n < 6 ? 'Next' : 'Submit' }).click()
  }
  expect(sawHtml).toBe(true)

  // 1 covered, 1 partial and 1 missing point in every answer.
  await expect(page.getByText('Overall score')).toBeVisible()
  await expect(page.getByText('50%').first()).toBeVisible()
  const login = page.getByRole('article').filter({ hasText: 'Why does check_password() compare' })
  await expect(login.getByRole('figure')).toContainText('app/login.py, lines 1 to 4')
  await expect(login.getByRole('figure')).toContainText('raise ValueError("Wrong login")')
  await expect(page.getByText(HTML_IN_CODE).first()).toBeAttached()
  expect(await page.evaluate(() => 'hacked' in window)).toBe(false)

  // The same commit is not read again.
  await page.getByRole('link', { name: 'Practise again' }).click()
  await page.getByLabel('GitHub link').fill('https://github.com/asha/library')
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Read my code' }).click()
  await expect(page.getByLabel('Technologies')).toHaveValue('Python, FastAPI, SQLite')
})
