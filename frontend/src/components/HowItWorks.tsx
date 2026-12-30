const steps = [
  ['Add your resume or project', 'A text-based PDF, or the link of a public GitHub repo.'],
  ['Answer 6 to 8 questions', 'They come from your own skills and projects.'],
  ['Read your report', 'See what you covered, what you missed and a sample answer.'],
]

/** For the landing page and for a dashboard without interviews. */
export function HowItWorks() {
  return (
    <ol className="grid gap-5 sm:grid-cols-3 sm:gap-8">
      {steps.map(([title, text], index) => (
        <li key={title}>
          <p className="font-semibold">
            {index + 1}. {title}
          </p>
          <p className="mt-1 text-muted">{text}</p>
        </li>
      ))}
    </ol>
  )
}
