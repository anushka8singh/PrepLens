type Props = {
  code?: string | null
  file?: string | null
  /** The line of the file where the code starts. */
  start_line?: number | null
}

/**
 * The part of the user's repo that a question is about. Strangers may have written
 * it, so it only goes to React as text, never as HTML.
 */
export function CodeBlock({ code, file, start_line }: Props) {
  if (!code || !file) return null
  const first = start_line ?? 1
  const lines = code.split('\n')
  const last = first + lines.length - 1

  return (
    <figure className="mt-5">
      <figcaption className="mb-2 break-words text-muted">
        <span className="font-semibold text-ink">{file}</span>
        {last > first ? `, lines ${first} to ${last}` : `, line ${first}`}
      </figcaption>
      {/* It can be scrolled, so the keyboard must be able to reach it. */}
      <pre
        role="region"
        aria-label={`Code from ${file}`}
        tabIndex={0}
        className="max-h-96 overflow-auto rounded-control border border-line bg-page py-3 font-mono text-sm leading-6"
      >
        <code className="block w-max min-w-full pr-4">
          {lines.map((line, index) => (
            // The number is made by CSS, so it is not copied with the code.
            <span
              key={index}
              data-line={first + index}
              className="block before:mr-4 before:inline-block before:w-9 before:text-right before:text-muted before:content-[attr(data-line)]"
            >
              {line.replace(/\r$/, '')}
              {'\n'}
            </span>
          ))}
        </code>
      </pre>
    </figure>
  )
}
