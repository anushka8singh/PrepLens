import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'

import { updateResume, type Project, type Resume } from '../api/resumes'
import { createSession } from '../api/sessions'
import { Button } from '../components/Button'
import { Card } from '../components/Card'
import { Input, Textarea } from '../components/Input'
import { StatusMessage } from '../components/StatusMessage'
import { useFocusInvalid } from '../hooks/useFocusInvalid'

const COUNTS = [6, 7, 8]

/** One project while it is edited. The technologies are one line of text here. */
type Draft = { key: number; name: string; description: string; tech: string; added?: boolean }

/** "React, SQL,, react" becomes ["React", "SQL"]. */
export function splitList(text: string): string[] {
  const seen = new Map<string, string>()
  for (const part of text.split(/[,\n]/)) {
    const item = part.trim()
    if (item && !seen.has(item.toLowerCase())) seen.set(item.toLowerCase(), item)
  }
  return [...seen.values()]
}

const toDraft = (project: Project, key: number): Draft => ({
  key,
  name: project.name,
  description: project.description,
  tech: project.tech_stack.join(', '),
})

const toProject = (draft: Draft): Project => ({
  name: draft.name.trim(),
  description: draft.description.trim(),
  tech_stack: splitList(draft.tech),
})

const isEmpty = ({ name, description, tech }: Draft) => !(name + description + tech).trim()

export function ConfirmForm({ resume }: { resume: Resume }) {
  const parsed = resume.parsed!
  const navigate = useNavigate()
  const client = useQueryClient()
  const form = useRef<HTMLFormElement>(null)
  const addButton = useRef<HTMLButtonElement>(null)
  const nextKey = useRef(parsed.projects.length)

  const [skills, setSkills] = useState(parsed.skills.join(', '))
  const [projects, setProjects] = useState(() => parsed.projects.map(toDraft))
  const [count, setCount] = useState(7)
  // Set by a Start with mistakes in the form. The messages go away as they are fixed.
  const [failure, setFailure] = useState<object>()
  useFocusInvalid(form, failure)

  const isUnnamed = (draft: Draft) => !isEmpty(draft) && !draft.name.trim()
  const hasNothing =
    splitList(skills).length === 0 &&
    projects.every(isEmpty) &&
    parsed.experience.length === 0

  const start = useMutation({
    mutationFn: async () => {
      const changes = {
        skills: splitList(skills),
        projects: projects.filter((draft) => !isEmpty(draft)).map(toProject),
      }
      const saved = { skills: parsed.skills, projects: parsed.projects }
      if (!sameContent(changes, saved)) {
        const updated = await updateResume(resume.id, changes)
        client.setQueryData(['resume', resume.id], updated)
      }
      return createSession({ type: 'resume', source_id: resume.id, question_count: count })
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ['sessions'] }),
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    if (start.isPending) return
    if (hasNothing || projects.some(isUnnamed)) return setFailure({})
    setFailure(undefined)
    start.mutate(undefined, { onSuccess: ({ id }) => navigate(`/interview/${id}`) })
  }

  function change(key: number, part: Partial<Draft>) {
    setProjects((all) => all.map((item) => (item.key === key ? { ...item, ...part } : item)))
  }

  function add() {
    const empty = { key: nextKey.current++, name: '', description: '', tech: '', added: true }
    setProjects((all) => [...all, empty])
  }

  function remove(key: number) {
    setProjects((all) => all.filter((item) => item.key !== key))
    // The pressed button is gone, so give the keyboard a new place.
    addButton.current?.focus()
  }

  return (
    <form ref={form} noValidate onSubmit={submit} className="flex max-w-3xl flex-col gap-6">
      <p className="text-muted">
        We found this in <span className="break-words">{resume.file_name}</span>. Correct
        what is wrong, because your questions come from it.
      </p>

      <Card>
        <Textarea
          label="Skills"
          hint="Separate them with commas."
          error={
            failure && hasNothing ? 'Add at least one skill or project for your questions.' : undefined
          }
          value={skills}
          onChange={(event) => setSkills(event.target.value)}
        />
      </Card>

      <section aria-labelledby="projects" className="flex flex-col gap-4">
        <h2 id="projects" className="text-xl font-semibold">
          Projects
        </h2>
        {projects.length === 0 && <p className="text-muted">No projects yet.</p>}
        {projects.map((draft, index) => (
          <Card key={draft.key}>
            <div role="group" aria-label={`Project ${index + 1}`} className="flex flex-col gap-4">
              <Input
                label="Project name"
                autoFocus={draft.added}
                error={failure && isUnnamed(draft) ? 'Give this project a name.' : undefined}
                value={draft.name}
                onChange={(event) => change(draft.key, { name: event.target.value })}
              />
              <Textarea
                label="What it does and what you did"
                value={draft.description}
                onChange={(event) => change(draft.key, { description: event.target.value })}
              />
              <Input
                label="Technologies"
                hint="Separate them with commas."
                value={draft.tech}
                onChange={(event) => change(draft.key, { tech: event.target.value })}
              />
              <Button
                variant="quiet"
                className="self-start px-2!"
                aria-label={`Remove project ${index + 1}`}
                onClick={() => remove(draft.key)}
              >
                Remove project
              </Button>
            </div>
          </Card>
        ))}
        <Button ref={addButton} variant="secondary" className="self-start" onClick={add}>
          Add a project
        </Button>
      </section>

      <fieldset>
        <legend className="mb-3 text-xl font-semibold">How many questions?</legend>
        <div className="flex gap-3">
          {COUNTS.map((value) => (
            <label
              key={value}
              className="flex min-h-11 cursor-pointer items-center gap-2.5 rounded-control border border-muted bg-surface px-4 font-semibold has-checked:border-accent has-checked:bg-accent-soft"
            >
              <input
                type="radio"
                name="count"
                checked={count === value}
                onChange={() => setCount(value)}
                className="size-4 accent-accent"
              />
              {value}
            </label>
          ))}
        </div>
      </fieldset>

      {start.error && <StatusMessage tone="error">{start.error.message}</StatusMessage>}
      <Button type="submit" disabled={start.isPending} className="sm:self-start">
        {start.isPending ? 'Starting...' : 'Start interview'}
      </Button>
    </form>
  )
}

type Editable = { skills: string[]; projects: Project[] }

/** Compares the values only, because the order of the keys in JSON can differ. */
function sameContent(a: Editable, b: Editable): boolean {
  const values = ({ skills, projects }: Editable) =>
    JSON.stringify([skills, projects.map((p) => [p.name, p.description, p.tech_stack])])
  return values(a) === values(b)
}
