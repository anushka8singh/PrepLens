import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router'

import { ApiError } from '../api/client'
import { addRepo } from '../api/repos'
import { Button } from '../components/Button'
import { Card } from '../components/Card'
import { Consent } from '../components/Consent'
import { Input } from '../components/Input'
import { StatusMessage } from '../components/StatusMessage'
import { useFocusInvalid } from '../hooks/useFocusInvalid'
import { RepoProgress } from './RepoProgress'

type Errors = { link?: string; consent?: string }

/** The backend refused this link, so another one is needed. */
const isAboutLink = (error: Error) =>
  error instanceof ApiError && (error.code.startsWith('REPO_') || error.field === 'url')

/** First the link, then the progress. The id is in the address, so a refresh keeps it. */
export function ProjectPage() {
  const id = useSearchParams()[0].get('repo')
  return id ? <RepoProgress key={id} id={id} /> : <LinkForm />
}

function LinkForm() {
  const navigate = useNavigate()
  const client = useQueryClient()
  const form = useRef<HTMLFormElement>(null)
  const [link, setLink] = useState('')
  const [consent, setConsent] = useState(false)
  const [errors, setErrors] = useState<Errors>({})
  const [failure, setFailure] = useState<object>()
  const add = useMutation({ mutationFn: addRepo })
  useFocusInvalid(form, failure)

  function fail(found: Errors) {
    setErrors(found)
    setFailure(found)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (add.isPending) return
    const found: Errors = {
      link: link.trim() ? undefined : 'Enter the link of your repo first.',
      consent: consent ? undefined : 'We need your permission to read the code.',
    }
    add.reset()
    if (found.link || found.consent) return fail(found)

    setErrors({})
    add.mutate(link.trim(), {
      onSuccess: ({ id }) => {
        // The same repo may be here from before, when it had failed.
        client.removeQueries({ queryKey: ['repo', id] })
        navigate(`/new/project?repo=${id}`)
      },
      onError: (error) => {
        if (isAboutLink(error)) fail({ link: error.message })
      },
    })
  }

  return (
    <Card className="max-w-2xl">
      <title>Add your project | PrepLens</title>
      <h1 className="text-2xl font-semibold">Add your project</h1>
      <form ref={form} noValidate onSubmit={submit} className="mt-6 flex flex-col gap-6">
        <Input
          label="GitHub link"
          type="url"
          autoComplete="off"
          placeholder="https://github.com/owner/repo"
          hint="A public repo with Python, JavaScript or TypeScript code, up to 200 code files."
          error={errors.link}
          disabled={add.isPending}
          value={link}
          onChange={(event) => {
            setLink(event.target.value)
            setErrors(({ consent }) => ({ consent }))
          }}
        />

        <Consent
          title="What happens to your code"
          label="I agree that this code and my answers are used in this way."
          error={errors.consent}
          checked={consent}
          disabled={add.isPending}
          onChange={(checked) => {
            setConsent(checked)
            setErrors(({ link }) => ({ link }))
          }}
        >
          <li>We read the code of the latest commit and keep a copy of it. We never run it.</li>
          <li>
            Before that, we remove the passwords and keys we find. We may miss
            some, so do not add a repo that has real ones in it.
          </li>
          <li>
            The code, the README and your answers go to Google Gemini, which
            writes the questions and checks the answers. Google may use this
            data to improve its products.
          </li>
          <li>If other people wrote parts of the code, ask them first.</li>
        </Consent>

        {add.error && !isAboutLink(add.error) && (
          <StatusMessage tone="error">{add.error.message}</StatusMessage>
        )}
        <Button type="submit" disabled={add.isPending} className="sm:self-start">
          {add.isPending ? 'Checking the link...' : 'Read my code'}
        </Button>
      </form>
    </Card>
  )
}
