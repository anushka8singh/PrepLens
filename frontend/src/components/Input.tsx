import { useId, type ComponentProps } from 'react'

type Props = Omit<ComponentProps<'input'>, 'id' | 'className'> & {
  label: string
  hint?: string
  error?: string
}

export function Input({ label, hint, error, ...rest }: Props) {
  const id = useId()
  const note = error ?? hint

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      <input
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={note ? `${id}-note` : undefined}
        className="min-h-11 w-full rounded-control border border-muted bg-surface px-3.5 aria-invalid:border-2 aria-invalid:border-danger"
        {...rest}
      />
      {note && (
        <p id={`${id}-note`} className={error ? 'text-danger' : 'text-muted'}>
          {note}
        </p>
      )}
    </div>
  )
}
