import { useQuery } from '@tanstack/react-query'

import { getHealth } from '../api/health'

export function HomePage() {
  const { data, isPending } = useQuery({
    queryKey: ['health'],
    queryFn: getHealth,
    retry: false,
  })

  let message = 'Backend not reachable'
  if (isPending) message = 'Checking...'
  else if (data?.status === 'ok') message = 'Backend connected'

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-3 bg-slate-50 p-6 text-slate-900">
      <h1 className="text-3xl font-semibold">PrepLens</h1>
      <p role="status" className="text-slate-600">
        {message}
      </p>
    </main>
  )
}
