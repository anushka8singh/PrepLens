import { expect, test } from '@playwright/test'

import { signUp } from './sign-up'

// The answers of the fake LLM are in backend/tests/e2e_server.py.
const ANSWER = 'I used an index, so the search was faster.'

test('a new user gets from signup to the report', async ({ page }) => {
  let uploads = 0
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/resumes')) uploads++
  })
  await signUp(page, 'asha')

  await expect(page.getByText('You have no interviews yet.')).toBeVisible()
  await page.getByRole('link', { name: 'Start a resume interview' }).click()

  await page.getByLabel('Resume', { exact: true }).setInputFiles('e2e/resume.pdf')
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Upload resume' }).click()

  await expect(page.getByLabel('Skills')).toHaveValue('Python, SQL')
  await page.getByLabel('Skills').fill('Python, SQL, Docker')
  await page.getByRole('radio', { name: '6' }).check()
  await page.getByRole('button', { name: 'Start interview' }).click()

  // Answer five questions and leave the last one empty.
  for (let n = 1; n <= 5; n++) {
    await expect(page.getByText(`Question ${n} / 6`)).toBeVisible()
    await page.getByLabel('Your answer').fill(ANSWER)
    await page.getByRole('button', { name: 'Next' }).click()
  }
  await expect(page.getByText('Question 6 / 6')).toBeVisible()

  await page.getByRole('button', { name: 'Previous' }).click()
  await expect(page.getByText('Question 5 / 6')).toBeVisible()
  await page.reload()
  await expect(page.getByText('Question 5 / 6')).toBeVisible()
  await expect(page.getByLabel('Your answer')).toHaveValue(ANSWER)
  await page.getByRole('button', { name: 'Next' }).click()

  await page.getByRole('button', { name: 'Submit' }).click()
  await expect(page.getByRole('heading', { name: 'Question 6 has no answer' })).toBeVisible()
  await page.getByRole('button', { name: 'Submit anyway' }).click()

  // Five answers with 1 covered, 1 partial and 1 missing point: 5 x 50% / 6.
  await expect(page.getByText('42%')).toBeVisible()
  const first = page.getByRole('article').first()
  await expect(first).toContainText('Covered: Names the idea')
  await expect(first).toContainText('Partly covered: Gives a reason')
  await expect(first).toContainText('Missing: Names a limit')
  await expect(first).toContainText('A made-up sample answer.')
  await first.getByRole('button', { name: 'I disagree' }).click()
  await expect(first).toContainText('You disagreed with this grading.')

  await page.getByRole('link', { name: 'Back to the dashboard' }).click()
  await expect(page.getByRole('link', { name: /^Resume interview/ })).toContainText('42%')

  // The empty answer made one topic weak. Practise only that one.
  await page.getByRole('link', { name: /^Resume interview/ }).click()
  await page.getByRole('button', { name: 'Practise weak topics' }).click()
  for (let n = 1; n <= 4; n++) {
    await expect(page.getByText(`Question ${n} / 4`)).toBeVisible()
    await expect(page.getByText('Topic: Skills')).toBeVisible()
    await page.getByLabel('Your answer').fill(ANSWER)
    await page.getByRole('button', { name: n < 4 ? 'Next' : 'Submit' }).click()
  }
  await expect(page.getByText('Overall score')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Practise weak topics' })).toHaveCount(0)
  await page.getByRole('link', { name: 'Back to the dashboard' }).click()
  await expect(page.getByRole('link', { name: 'Practice from your resume' })).toContainText('50%')

  // A second interview from the saved resume, with its corrections, without an upload.
  await page.getByRole('link', { name: 'Start a resume interview' }).click()
  await page.getByRole('link', { name: 'Use this resume: resume.pdf' }).click()
  await expect(page.getByLabel('Skills')).toHaveValue('Python, SQL, Docker')
  await page.getByRole('radio', { name: '6' }).check()
  await page.getByRole('button', { name: 'Start interview' }).click()
  await expect(page.getByText('Question 1 / 6')).toBeVisible()
  expect(uploads).toBe(1)

  // The first report still opens after the resume is deleted.
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await page.getByRole('link', { name: 'Start a resume interview' }).click()
  await page.getByRole('button', { name: 'Delete resume.pdf' }).click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(page.getByText('resume.pdf was deleted.')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Upload your resume' })).toBeVisible()
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await page.getByRole('link', { name: /^Resume interview.*42%/ }).click()
  await expect(page.getByText('From your resume: Library App').first()).toBeVisible()

  await page.getByRole('button', { name: 'Log out' }).click()
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { name: 'Log in' })).toBeVisible()
})
