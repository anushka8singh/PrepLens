import { useId, type ReactNode } from 'react'

type Props = {
  title: string
  /** List items that say what happens to the data. */
  children: ReactNode
  /** What the user agrees to. */
  label: string
  error?: string
  checked: boolean
  disabled: boolean
  onChange: (checked: boolean) => void
}

/** The privacy notice and its checkbox, shown before anything is sent. */
export function Consent({ title, children, label, error, checked, disabled, onChange }: Props) {
  const id = useId()

  return (
    <>
      <section aria-labelledby={`${id}-title`}>
        <h2 id={`${id}-title`} className="font-semibold">
          {title}
        </h2>
        <ul className="mt-2 list-disc space-y-1.5 pl-5 text-muted">{children}</ul>
      </section>

      <div>
        <label className="flex min-h-11 cursor-pointer items-start gap-3 py-2">
          <input
            type="checkbox"
            checked={checked}
            disabled={disabled}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? `${id}-note` : undefined}
            onChange={(event) => onChange(event.target.checked)}
            className="mt-0.5 size-5 shrink-0 accent-accent"
          />
          <span>{label}</span>
        </label>
        {error && (
          <p id={`${id}-note`} className="text-danger">
            {error}
          </p>
        )}
      </div>
    </>
  )
}
