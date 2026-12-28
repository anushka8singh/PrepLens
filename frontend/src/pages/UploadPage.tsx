import { useMutation } from '@tanstack/react-query'
import { useId, useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'

import { ApiError } from '../api/client'
import { uploadResume } from '../api/resumes'
import { Button } from '../components/Button'
import { Card } from '../components/Card'
import { Input } from '../components/Input'
import { StatusMessage } from '../components/StatusMessage'
import { useFocusInvalid } from '../hooks/useFocusInvalid'

const MAX_MB = 5

type Errors = { file?: string; consent?: string }

/** A quick check for a fast answer. The backend checks the content of the file. */
function checkFile(file: File | undefined): string | undefined {
  if (!file) return 'Choose your resume first.'
  // Some computers do not know the type of a file, so the name is enough too.
  if (file.type !== 'application/pdf' && !/\.pdf$/i.test(file.name)) {
    return 'This is not a PDF. Please choose a PDF file.'
  }
  if (file.size > MAX_MB * 1024 * 1024) return `The file is larger than ${MAX_MB} MB.`
  return undefined
}

/** The backend refused this file, so another one is needed. */
const isAboutFile = (error: Error) =>
  error instanceof ApiError &&
  (error.code.startsWith('RESUME_') || error.code === 'CONTENT_TOO_LARGE')

export function UploadPage() {
  const navigate = useNavigate()
  const form = useRef<HTMLFormElement>(null)
  const consentId = useId()
  const [file, setFile] = useState<File>()
  const [consent, setConsent] = useState(false)
  const [errors, setErrors] = useState<Errors>({})
  const [failure, setFailure] = useState<object>()
  const upload = useMutation({ mutationFn: uploadResume })
  useFocusInvalid(form, failure)

  function fail(found: Errors) {
    setErrors(found)
    setFailure(found)
  }

  function choose(chosen: File | undefined) {
    setFile(chosen)
    upload.reset()
    setErrors(({ consent }) => ({ consent, file: chosen && checkFile(chosen) }))
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (upload.isPending) return
    const found: Errors = {
      file: checkFile(file),
      consent: consent ? undefined : 'We need your permission to read the resume.',
    }
    upload.reset()
    if (!file || found.file || found.consent) return fail(found)

    setErrors({})
    // These run only while this page is open, so a user who left stays where they are.
    upload.mutate(file, {
      onSuccess: ({ id }) => navigate(`/new/resume/${id}/confirm`),
      onError: (error) => {
        if (isAboutFile(error)) fail({ file: error.message })
      },
    })
  }

  return (
    <Card className="max-w-2xl">
      <title>Upload your resume | PrepLens</title>
      <h1 className="text-2xl font-semibold">Upload your resume</h1>
      <form ref={form} noValidate onSubmit={submit} className="mt-6 flex flex-col gap-6">
        <Input
          label="Resume"
          type="file"
          accept=".pdf,application/pdf"
          hint={`A PDF with real text, not a scan. Up to ${MAX_MB} MB and 5 pages.`}
          error={errors.file}
          disabled={upload.isPending}
          onChange={(event) => choose(event.target.files?.[0])}
        />

        <section aria-labelledby={`${consentId}-title`}>
          <h2 id={`${consentId}-title`} className="font-semibold">
            What happens to your resume
          </h2>
          <ul className="mt-2 list-disc space-y-1.5 pl-5 text-muted">
            <li>We keep the text of your resume, never the PDF file.</li>
            <li>
              Before that, we remove the phone numbers, email addresses, postal
              addresses and links we find. Your name and the names of colleges
              and companies can stay in the text.
            </li>
            <li>
              The text and your answers go to Google Gemini, which writes the
              questions and checks the answers. Google may use this data to
              improve its products.
            </li>
          </ul>
        </section>

        <div>
          <label className="flex min-h-11 cursor-pointer items-start gap-3 py-2">
            <input
              type="checkbox"
              checked={consent}
              disabled={upload.isPending}
              aria-invalid={errors.consent ? true : undefined}
              aria-describedby={errors.consent ? `${consentId}-note` : undefined}
              onChange={(event) => {
                setConsent(event.target.checked)
                setErrors(({ file }) => ({ file }))
              }}
              className="mt-0.5 size-5 shrink-0 accent-accent"
            />
            <span>I agree that my resume and answers are used in this way.</span>
          </label>
          {errors.consent && (
            <p id={`${consentId}-note`} className="text-danger">
              {errors.consent}
            </p>
          )}
        </div>

        {upload.error && !isAboutFile(upload.error) && (
          <StatusMessage tone="error">{upload.error.message}</StatusMessage>
        )}
        <Button type="submit" disabled={upload.isPending} className="sm:self-start">
          {upload.isPending ? 'Uploading...' : 'Upload resume'}
        </Button>
      </form>
    </Card>
  )
}
