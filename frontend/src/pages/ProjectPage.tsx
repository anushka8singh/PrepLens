import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router'

import { ApiError } from '../api/client'
import { POLL_MS } from '../api/queryClient'
import { addRepo, deleteRepo, listRepos, type SavedRepo } from '../api/repos'
import { Button } from '../components/Button'
import { Card } from '../components/Card'
import { Consent } from '../components/Consent'
import { Input } from '../components/Input'
import type { SavedItem } from '../components/SavedList'
import { SavedPage } from '../components/SavedPage'
import { StatusMessage } from '../components/StatusMessage'
import { useFocusInvalid } from '../hooks/useFocusInvalid'
import { isWorking } from '../hooks/useRepo'
import { RepoProgress } from './RepoProgress'

type Errors = { link?: string; consent?: string }

/** The backend refused this link, so another one is needed. */
const isAboutLink = (error: Error) =>
  error instanceof ApiError && (error.code.startsWith('REPO_') || error.field === 'url')

export const kind = {
  listKey: 'repos',
  itemKey: 'repo',
  question: 'Delete this project? Your past interviews and reports stay.',
  remove: deleteRepo,
}

export function toItem(repo: SavedRepo): SavedItem {
  const { id, status, owner, name, created_at } = repo
  const progress = `/new/project?repo=${id}`
  const saved = { id, name: `${owner}/${name}`, created_at }
  if (status === 'ready') {
    return { ...saved, open: { to: `/new/project/${id}/confirm`, label: 'Interview me again' } }
  }
  return status === 'failed'
    ? { ...saved, note: 'Did not finish.', open: { to: progress, label: 'Try again' } }
    : { ...saved, note: 'Getting ready...', open: { to: progress, label: 'See progress' } }
}

/** First a saved project or a link, then the progress. The id is in the address, so a refresh keeps it. */
export function ProjectPage() {
  const id = useSearchParams()[0].get('repo')
  return id ? <RepoProgress key={id} id={id} /> : <ChooseProject />
}

function ChooseProject() {
  const repos = useQuery({
    queryKey: ['repos'],
    queryFn: ({ signal }) => listRepos(signal),
    refetchInterval: ({ state }) => (state.data?.some(isWorking) ? POLL_MS : false),
  })
  return (
    <SavedPage
      query={repos}
      toItem={toItem}
      kind={kind}
      titles={{ choose: 'Choose your project', add: 'Add your project' }}
      listTitle="Your saved projects"
      form={(Heading) => <LinkForm Heading={Heading} />}
    />
  )
}

function LinkForm({ Heading }: { Heading: 'h1' | 'h2' }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const form = useRef<HTMLFormElement>(null)
  const [link, setLink] = useState('')
  const [consent, setConsent] = useState(false)
  const [errors, setErrors] = useState<Errors>({})
  const [failure, setFailure] = useState<object>()
  const add = useMutation({
    mutationFn: addRepo,
    onSuccess: () => client.invalidateQueries({ queryKey: ['repos'] }),
  })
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
    <Card>
      <Heading className={`font-bold ${Heading === 'h1' ? 'text-3xl' : 'text-xl'}`}>
        {Heading === 'h1' ? 'Add your project' : 'Add another project'}
      </Heading>
      {Heading === 'h2' && (
        <p className="mt-2 text-muted">
          Changed your code since last time? Add the link again to use the newest version.
        </p>
      )}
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
            The code, the README and your answers are shared with Google, which
            may use them to improve its products. When our Google limit is used
            up, parts of them are shared with Groq, another AI company, instead.
          </li>
          <li>If other people wrote parts of the code, ask them first.</li>
        </Consent>

        {add.error && !isAboutLink(add.error) && (
          <StatusMessage tone="error">{add.error.message}</StatusMessage>
        )}
        <Button type="submit" disabled={add.isPending} className="sm:self-start">
          {add.isPending ? 'One moment...' : 'Continue'}
        </Button>
      </form>
    </Card>
  )
}
