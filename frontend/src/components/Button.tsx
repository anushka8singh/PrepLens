import type { ComponentProps } from 'react'

type Variant = 'primary' | 'secondary' | 'quiet'

const looks: Record<Variant, string> = {
  primary: 'border-accent bg-accent text-white enabled:hover:bg-accent-dark',
  secondary: 'border-muted bg-surface text-ink enabled:hover:bg-accent-soft',
  quiet: 'border-transparent text-accent enabled:hover:bg-accent-soft',
}

type Props = ComponentProps<'button'> & { variant?: Variant }

export function Button({
  variant = 'primary',
  type = 'button',
  className = '',
  ...rest
}: Props) {
  return (
    <button
      type={type}
      className={`inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-control border px-5 font-semibold disabled:cursor-not-allowed disabled:opacity-60 ${looks[variant]} ${className}`}
      {...rest}
    />
  )
}
