import { StatusMessage } from '../components/StatusMessage'

type Props = { title: string; message: string }

/** For unknown addresses and for crashes. Uses a plain link, which reloads the app. */
export function ErrorPage({ title, message }: Props) {
  return (
    <div className="mx-auto flex max-w-xl flex-col gap-4">
      <title>{`${title} | PrepLens`}</title>
      <h1 className="text-3xl font-bold">{title}</h1>
      <StatusMessage tone="error">{message}</StatusMessage>
      <a
        href="/"
        className="inline-flex min-h-11 items-center self-start text-accent underline"
      >
        Go to the home page
      </a>
    </div>
  )
}
