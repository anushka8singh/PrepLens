type Props = {
  /** What is counted, such as "Question". Shown as "Question 3 / 7". */
  label: string
  value: number
  max: number
}

export function Progress({ label, value, max }: Props) {
  const percent = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0
  const text = `${label} ${value} / ${max}`

  return (
    <div className="flex flex-col gap-2.5">
      <p className="font-semibold">{text}</p>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={max}
        aria-valuenow={value}
        aria-valuetext={text}
        className="h-1.5 overflow-hidden rounded-full bg-line"
      >
        <div className="h-full bg-accent" style={{ width: `${percent}%` }} />
      </div>
    </div>
  )
}
