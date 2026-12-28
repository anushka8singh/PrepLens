import { Card } from './Card'

type Props = { title: string; text: string }

/** For slow work on the server, such as reading a resume. */
export function Waiting({ title, text }: Props) {
  return (
    <Card className="max-w-xl">
      <div role="status" className="flex items-start gap-4">
        <span
          aria-hidden="true"
          className="mt-1 size-6 shrink-0 rounded-full border-3 border-line border-t-accent motion-safe:animate-spin"
        />
        <div>
          <p className="text-lg font-semibold">{title}</p>
          <p className="mt-1 text-muted">{text}</p>
        </div>
      </div>
    </Card>
  )
}
