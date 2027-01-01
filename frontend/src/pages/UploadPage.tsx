import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'

import { ApiError } from '../api/client'
import { POLL_MS } from '../api/queryClient'
import { deleteResume, listResumes, uploadResume, type SavedResume } from '../api/resumes'
import { Button } from '../components/Button'
import { Card } from '../components/Card'
import { Consent } from '../components/Consent'
import { Input } from '../components/Input'
import type { SavedItem } from '../components/SavedList'
import { SavedPage } from '../components/SavedPage'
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

export const kind = {
  listKey: 'resumes',
  itemKey: 'resume',
  question: 'Delete this resume? Your past interviews and reports stay.',
  remove: deleteResume,
}
const notes = { ready: undefined, processing: 'Getting ready...', failed: 'Could not be read.' }

export function toItem({ id, status, file_name, created_at }: SavedResume): SavedItem {
  const label = status === 'ready' ? 'Use this resume' : 'Try again'
  return {
    id,
    name: file_name,
    created_at,
    note: notes[status],
    open: status === 'processing' ? undefined : { to: `/new/resume/${id}/confirm`, label },
  }
}

/** Pick a saved resume or upload a new one. */
export function UploadPage() {
  const resumes = useQuery({
    queryKey: ['resumes'],
    queryFn: ({ signal }) => listResumes(signal),
    refetchInterval: ({ state }) =>
      state.data?.some(({ status }) => status === 'processing') ? POLL_MS : false,
  })
  return (
    <SavedPage
      query={resumes}
      toItem={toItem}
      kind={kind}
      titles={{ choose: 'Choose your resume', add: 'Upload your resume' }}
      listTitle="Your saved resumes"
      form={(Heading) => <UploadForm Heading={Heading} />}
    />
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
      <Heading className={`font-bold ${Heading === 'h1' ? 'text-3xl' : 'text-xl'}`}>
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
            The text and your answers are shared with Google, which may use them
            to improve its products. When our Google limit is used up, they are
            shared with Groq, another AI company, instead.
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
