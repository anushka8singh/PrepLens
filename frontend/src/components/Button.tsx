import type { ComponentProps } from 'react'
import { Link } from 'react-router'

type Variant = 'primary' | 'secondary' | 'quiet'

const base =
  'inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-control border px-5 font-semibold disabled:cursor-not-allowed disabled:opacity-60'

const looks: Record<Variant, string> = {
  primary: 'border-accent bg-accent text-white not-disabled:hover:bg-accent-dark',
  secondary: 'border-muted bg-surface text-ink not-disabled:hover:bg-accent-soft',
  quiet: 'border-transparent text-accent not-disabled:hover:bg-accent-soft',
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
