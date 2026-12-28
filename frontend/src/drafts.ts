import type { Answer } from './api/questions'

/**
 * Answers that are not saved on the server yet. They survive a refresh or a new
 * login. The browser deletes them when the tab is closed.
 */
const PREFIX = 'draft:'

export function readDraft(questionId: string): Answer | undefined {
  try {
    const draft = JSON.parse(sessionStorage.getItem(PREFIX + questionId) ?? 'null')
    return typeof draft?.text === 'string' ? draft : undefined
  } catch {
    return undefined // The browser does not allow storage.
  }
}

export function writeDraft(questionId: string, answer: Answer | undefined) {
  try {
    if (answer === undefined) sessionStorage.removeItem(PREFIX + questionId)
    else sessionStorage.setItem(PREFIX + questionId, JSON.stringify(answer))
  } catch {
    // The text is still on the screen, so the interview goes on without a copy.
  }
}

export function clearDrafts() {
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (key.startsWith(PREFIX)) sessionStorage.removeItem(key)
    }
  } catch {
    // Nothing was stored.
  }
}
