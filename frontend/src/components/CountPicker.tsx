const COUNTS = [6, 7, 8]
export const DEFAULT_COUNT = 7

type Props = { value: number; onChange: (count: number) => void }

export function CountPicker({ value, onChange }: Props) {
  return (
    <fieldset>
      <legend className="mb-3 text-xl font-semibold">How many questions?</legend>
      <div className="flex gap-3">
        {COUNTS.map((count) => (
          <label
            key={count}
            className="flex min-h-11 cursor-pointer items-center gap-2.5 rounded-control border border-muted bg-surface px-4 font-semibold has-checked:border-accent has-checked:bg-accent-soft"
          >
            <input
              type="radio"
              name="count"
              checked={value === count}
              onChange={() => onChange(count)}
              className="size-4 accent-accent"
            />
            {count}
          </label>
        ))}
      </div>
    </fieldset>
  )
}
