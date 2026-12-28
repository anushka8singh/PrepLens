import { useEffect, type RefObject } from 'react'

/** Moves to the first field with an error, each time `failure` is a new object. */
export function useFocusInvalid(form: RefObject<HTMLElement | null>, failure: unknown) {
  useEffect(() => {
    if (failure) form.current?.querySelector<HTMLElement>('[aria-invalid]')?.focus()
  }, [form, failure])
}
