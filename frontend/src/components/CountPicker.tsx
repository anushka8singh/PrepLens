const COUNTS = [6, 7, 8]
export const DEFAULT_COUNT = 7

type Props = { value: number; onChange: (count: number) => void }

export function CountPicker({ value, onChange }: Props) {
  return (
    <fieldset>
      <legend className="mb-3 text-xl font-bold">How many questions?</legend>
      <div className="flex gap-3">
        {COUNTS.map((count) => (
          <label
            key={count}
            className="flex min-h-14 flex-1 cursor-pointer items-center justify-center gap-3 rounded-control border-2 border-line bg-surface px-5 text-xl font-bold hover:border-accent sm:flex-none has-checked:border-accent has-checked:bg-accent-soft"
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
