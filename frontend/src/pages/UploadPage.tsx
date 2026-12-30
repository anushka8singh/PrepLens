import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'

import { ApiError } from '../api/client'
import { POLL_MS } from '../api/queryClient'
import { listResumes, uploadResume } from '../api/resumes'
import { Button } from '../components/Button'
import { Card } from '../components/Card'
import { Consent } from '../components/Consent'
import { Input } from '../components/Input'
import { LoadError } from '../components/LoadError'
import { SavedResumes } from '../components/SavedResumes'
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

/** Pick a saved resume or upload a new one. Without saved ones there is only the form. */
export function UploadPage() {
  const resumes = useQuery({
    queryKey: ['resumes'],
    queryFn: ({ signal }) => listResumes(signal),
    refetchInterval: ({ state }) =>
      state.data?.some(({ status }) => status === 'processing') ? POLL_MS : false,
  })
  const [deleted, setDeleted] = useState<string>()
  const message = useRef<HTMLDivElement>(null)
  // The pressed button is gone, so the keyboard and screen reader go to the message.
  useEffect(() => {
    if (deleted) message.current?.focus()
  }, [deleted])
  const hasSaved = !!resumes.data?.length

  if (resumes.isPending) {
    return (
      <p role="status" className="text-muted">
        Loading...
      </p>
    )
  }
  return (
    <div className="flex max-w-2xl flex-col gap-6">
      <title>{`${hasSaved ? 'Choose' : 'Upload'} your resume | PrepLens`}</title>
      {hasSaved && <h1 className="text-2xl font-semibold">Choose your resume</h1>}
      {deleted && (
        <div ref={message} tabIndex={-1} className="break-words outline-none">
          <StatusMessage tone="success">{deleted} was deleted.</StatusMessage>
        </div>
      )}
      {resumes.data ? (
        hasSaved && <SavedResumes resumes={resumes.data} onDeleted={setDeleted} />
      ) : (
        // The form below still works.
        <LoadError message={resumes.error.message} onRetry={resumes.refetch} />
      )}
      <UploadForm Heading={hasSaved ? 'h2' : 'h1'} />
    </div>
  )
}

function UploadForm({ Heading }: { Heading: 'h1' | 'h2' }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const form = useRef<HTMLFormElement>(null)
  const [file, setFile] = useState<File>()
  const [consent, setConsent] = useState(false)
  const [errors, setErrors] = useState<Errors>({})
  const [failure, setFailure] = useState<object>()
  const upload = useMutation({
    mutationFn: uploadResume,
    onSuccess: () => client.invalidateQueries({ queryKey: ['resumes'] }),
  })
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
    <Card>
      <Heading className={`font-semibold ${Heading === 'h1' ? 'text-2xl' : 'text-xl'}`}>
        {Heading === 'h1' ? 'Upload your resume' : 'Upload another resume'}
      </Heading>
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

        <Consent
          title="What happens to your resume"
          label="I agree that my resume and answers are used in this way."
          error={errors.consent}
          checked={consent}
          disabled={upload.isPending}
          onChange={(checked) => {
            setConsent(checked)
            setErrors(({ file }) => ({ file }))
          }}
        >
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
        </Consent>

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
