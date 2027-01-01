import { useId, type ComponentProps, type ReactNode } from 'react'

type FieldProps = { label: string; hint?: string; error?: string }

const look =
  'min-h-12 w-full rounded-control border border-muted/70 bg-surface px-3.5 hover:border-accent aria-invalid:border-2 aria-invalid:border-danger'

type InputProps = Omit<ComponentProps<'input'>, 'id' | 'className'> & FieldProps

export function Input({ label, hint, error, ...rest }: InputProps) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(link) => (
        <input
          className={`${look} file:mr-4 file:cursor-pointer file:rounded-control file:bg-accent file:px-4 file:py-2.5 file:font-semibold file:text-white ${rest.type === 'file' ? 'cursor-pointer border-2 border-dashed border-accent/50 bg-accent-soft/50 px-5! py-8' : ''}`}
          {...link}
          {...rest}
        />
      )}
    </Field>
  )
}

type TextareaProps = Omit<ComponentProps<'textarea'>, 'id' | 'className'> & FieldProps

/** Starts with `rows` lines and grows with its text where the browser can do that. */
export function Textarea({ label, hint, error, rows = 3, ...rest }: TextareaProps) {
  return (
    <Field label={label} hint={hint} error={error}>
      {(link) => (
        <textarea
          className={`${look} field-sizing-content py-2.5`}
          rows={rows}
          // A box that grows ignores `rows`, so the first height is set here too.
          style={{ minHeight: `calc(${rows}lh + 1.5rem)` }}
          {...link}
          {...rest}
        />
      )}
    </Field>
  )
}

type Link = { id: string; 'aria-invalid'?: true; 'aria-describedby'?: string }

/** The label above and the hint or error below, linked for screen readers. */
function Field({
  label,
  hint,
  error,
  children,
}: FieldProps & { children: (link: Link) => ReactNode }) {
  const id = useId()
  const note = error ?? hint

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      {children({
        id,
        'aria-invalid': error ? true : undefined,
        'aria-describedby': note ? `${id}-note` : undefined,
      })}
      {note && (
        <p id={`${id}-note`} className={error ? 'text-danger' : 'text-muted'}>
          {note}
        </p>
      )}
    </div>
  )
}
