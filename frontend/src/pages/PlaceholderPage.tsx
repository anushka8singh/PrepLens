import { Card } from '../components/Card'

/** Holds a route until its real page is built. Delete this when none is left. */
export function PlaceholderPage({ title }: { title: string }) {
  return (
    <Card className="max-w-xl">
      <title>{`${title} | PrepLens`}</title>
      <h1 className="text-2xl font-semibold">{title}</h1>
      <p className="mt-2 text-muted">This page is not built yet.</p>
    </Card>
  )
}
