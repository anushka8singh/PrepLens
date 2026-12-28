import { ButtonLink } from '../components/Button'
import { Card } from '../components/Card'
import { HowItWorks } from '../components/HowItWorks'
import { useCurrentUser } from '../hooks/useCurrentUser'

const examplePoints = [
  ['Covered', 'The server checks the signature of the token'],
  ['Partly covered', 'The token has an expiry time'],
  ['Missing', 'How to cancel a token before it expires'],
]

export function LandingPage() {
  const { data: user } = useCurrentUser()

  return (
    <div className="flex flex-col gap-12 py-2 sm:gap-16 sm:py-8">
      <title>PrepLens: mock interviews from your resume</title>

      <div className="grid items-center gap-10 lg:grid-cols-2 lg:gap-16">
        <div>
          <h1 className="text-3xl leading-tight font-semibold text-balance sm:text-4xl">
            Practise the interview your resume will get you
          </h1>
          <p className="mt-4 max-w-prose text-lg text-muted">
            PrepLens reads your resume, asks questions about your own work and
            shows how close each answer was.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            {user ? (
              <ButtonLink to="/dashboard">Go to your dashboard</ButtonLink>
            ) : (
              <>
                <ButtonLink to="/signup">Create an account</ButtonLink>
                <ButtonLink to="/login" variant="secondary">
                  Log in
                </ButtonLink>
              </>
            )}
          </div>
        </div>

        <Card>
          <p className="text-muted">Example from a report</p>
          <h2 className="mt-2 text-lg font-semibold">
            You used JWT for login. How does the server know that a token is
            still valid?
          </h2>
          <dl className="mt-4 divide-y divide-line border-t border-line">
            {examplePoints.map(([result, point]) => (
              <div key={result} className="grid gap-x-4 py-3 sm:grid-cols-[8rem_1fr]">
                <dt className="font-semibold">{result}</dt>
                <dd className="text-muted">{point}</dd>
              </div>
            ))}
          </dl>
          <p className="border-t border-line pt-3 font-semibold">Score: 50%</p>
        </Card>
      </div>

      <section aria-labelledby="how">
        <h2 id="how" className="mb-5 text-xl font-semibold">
          How it works
        </h2>
        <HowItWorks />
      </section>

      <section aria-labelledby="privacy" className="max-w-prose">
        <h2 id="privacy" className="text-xl font-semibold">
          Your resume stays yours
        </h2>
        <p className="mt-2 text-muted">
          We never save the PDF file. Phone numbers, email addresses and links
          are removed before the AI reads the text.
        </p>
      </section>
    </div>
  )
}
