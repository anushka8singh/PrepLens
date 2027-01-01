import type { ComponentProps } from 'react'
import { Link } from 'react-router'

/** `marker` and `outline` are for blue and dark areas. `danger` is for what cannot be undone. */
type Variant = 'primary' | 'secondary' | 'quiet' | 'marker' | 'outline' | 'danger'

const base =
  'inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-control border-2 px-5 font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-60'

const looks: Record<Variant, string> = {
  primary: 'border-accent bg-accent text-white not-disabled:hover:bg-accent-dark',
  secondary:
    'border-line bg-surface text-ink not-disabled:hover:border-accent not-disabled:hover:text-accent',
  quiet: 'border-transparent text-accent not-disabled:hover:bg-accent-soft',
  marker:
    'border-marker bg-marker text-ink not-disabled:hover:border-marker-dark not-disabled:hover:bg-marker-dark',
  outline:
    'border-white/60 text-white not-disabled:hover:border-white not-disabled:hover:bg-white/10',
  danger: 'border-danger bg-danger text-white not-disabled:hover:border-danger-dark not-disabled:hover:bg-danger-dark',
}

type ButtonProps = ComponentProps<'button'> & { variant?: Variant }

export function Button({
  variant = 'primary',
  type = 'button',
  className = '',
  ...rest
}: ButtonProps) {
  return <button type={type} className={`${base} ${looks[variant]} ${className}`} {...rest} />
}

type ButtonLinkProps = ComponentProps<typeof Link> & { variant?: Variant }

/** Looks like a button but opens a page, so it is a real link. */
export function ButtonLink({ variant = 'primary', className = '', ...rest }: ButtonLinkProps) {
  return <Link className={`${base} ${looks[variant]} ${className}`} {...rest} />
}
