/**
 * Answers that are typed but not saved on the server yet. They survive a
 * refresh or a new login. The browser deletes them when the tab is closed.
 */
const PREFIX = 'draft:'

export function readDraft(questionId: string): string | undefined {
  try {
    return sessionStorage.getItem(PREFIX + questionId) ?? undefined
  } catch {
    return undefined // The browser does not allow storage.
  }
}

export function writeDraft(questionId: string, text: string | undefined) {
  try {
    if (text === undefined) sessionStorage.removeItem(PREFIX + questionId)
    else sessionStorage.setItem(PREFIX + questionId, text)
  } catch {
    // The text is still on the screen, so typing goes on without a copy.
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
