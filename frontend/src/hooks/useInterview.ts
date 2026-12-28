import { queryOptions, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'

import { NO_ANSWER } from '../answers'
import { ApiError } from '../api/client'
import {
  getNext,
  getQuestion,
  saveAnswer,
  submitSession,
  type Answer,
  type SeenQuestion,
} from '../api/questions'
import { readDraft, writeDraft } from '../drafts'

const questionQuery = (sessionId: string, position: number) =>
  queryOptions({
    queryKey: ['question', sessionId, position],
    queryFn: ({ signal }) => getQuestion(sessionId, position, signal),
    staleTime: 60_000,
  })

/** The position of the newest question the user may open, and how many there are. */
const progressQuery = (client: QueryClient, sessionId: string) =>
  queryOptions({
    queryKey: ['interview-progress', sessionId],
    queryFn: async ({ signal }) => {
      const next = await getNext(sessionId, signal)
      if (next.done) return { newest: next.total, total: next.total }
      const { position, total, question } = next
      // Remember the question, so it is not loaded a second time.
      client.setQueryData<SeenQuestion>(questionQuery(sessionId, position).queryKey, {
        position,
        total,
        question,
        answer: null,
      })
      return { newest: position, total }
    },
    refetchOnWindowFocus: false,
  })

type SubmitInput = { force: boolean; open?: { questionId: string; answer: Answer } }

/** Where the user is in the interview, and every step they can take from there. */
export function useInterview(sessionId: string) {
  const client = useQueryClient()
  // The position is in the address, so a refresh opens the same question.
  const [params, setParams] = useSearchParams()
  const progress = useQuery(progressQuery(client, sessionId))
  const newest = progress.data?.newest ?? 0
  const wanted = Number(params.get('q'))
  const position = Number.isInteger(wanted) && wanted >= 1 && wanted <= newest ? wanted : newest
  const current = useQuery({ ...questionQuery(sessionId, position), enabled: position > 0 })

  async function save({ position, question }: SeenQuestion, newAnswer: Answer) {
    const { queryKey } = questionQuery(sessionId, position)
    // An older answer still on its way must not replace the new one.
    await client.cancelQueries({ queryKey })
    const answer = await saveAnswer(sessionId, question.id, newAnswer)
    client.setQueryData(queryKey, (old) => old && { ...old, answer })
    writeDraft(question.id, undefined)
  }

  /** Someone submitted in another tab, for example. Then the page has to change. */
  function onError(error: Error) {
    if (error instanceof ApiError && error.status === 409) {
      client.invalidateQueries({ queryKey: ['session', sessionId] })
    }
  }

  /** Save if needed and open another question. On an error the user stays here. */
  const move = useMutation({
    mutationFn: async ({ from, answer, to }: { from: SeenQuestion; answer: Answer; to: number }) => {
      // Going on without an answer is saved as an empty answer. Going back is not.
      const skipped = to > from.position && !from.answer
      if (skipped || answer.text !== (from.answer?.text ?? '')) await save(from, answer)
      if (to > newest) await client.fetchQuery(progressQuery(client, sessionId))
      await client.ensureQueryData(questionQuery(sessionId, to))
      return to
    },
    onSuccess: (to) => setParams({ q: String(to) }, { replace: true }),
    onError,
  })

  /**
   * Submit for grading. Unless `force` is set, empty answers stop it and their
   * positions are returned. `open` is the answer on the screen.
   */
  const submit = useMutation({
    mutationFn: async ({ force, open }: SubmitInput): Promise<number[]> => {
      const positions = Array.from({ length: progress.data!.total }, (_, index) => index + 1)
      const all = await Promise.all(
        positions.map((n) => client.fetchQuery({ ...questionQuery(sessionId, n), staleTime: 0 })),
      )
      const empty: number[] = []
      for (const item of all) {
        const saved = item.answer ?? NO_ANSWER
        // Also saves a change the user made earlier and then left the page.
        const draft = open?.questionId === item.question.id ? open.answer : readDraft(item.question.id)
        const answer = draft ?? saved
        if (answer.text !== saved.text) await save(item, answer)
        if (!answer.text.trim()) empty.push(item.position)
      }
      if (empty.length > 0 && !force) return empty

      await submitSession(sessionId)
      client.invalidateQueries({ queryKey: ['sessions'] })
      // InterviewPage sees the new status and opens the report.
      await client.invalidateQueries({ queryKey: ['session', sessionId] })
      return []
    },
    onError,
  })

  return { progress, position, current, move, submit }
}
