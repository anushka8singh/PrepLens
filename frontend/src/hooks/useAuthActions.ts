import { useMutation, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'

import { deleteAccount, login, logout, signup, type User } from '../api/auth'
import { CURRENT_USER_KEY } from '../api/queryClient'
import { clearDrafts } from '../drafts'

/** Changes the user and forgets everything loaded for the user before. */
async function switchUser(client: QueryClient, user: User | null) {
  // An older "who am I" answer must not arrive later and overwrite this one.
  await client.cancelQueries()
  client.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== CURRENT_USER_KEY[0] })
  client.setQueryData(CURRENT_USER_KEY, user)
}

// After a login or signup, GuestOnly sees the new user and opens the next page.

export function useLogin() {
  const client = useQueryClient()
  return useMutation({ mutationFn: login, onSuccess: (user) => switchUser(client, user) })
}

export function useSignup() {
  const client = useQueryClient()
  return useMutation({ mutationFn: signup, onSuccess: (user) => switchUser(client, user) })
}

export const useLogout = () => useLeave(logout)
export const useDeleteAccount = () => useLeave(deleteAccount)

function useLeave(mutationFn: () => Promise<void>) {
  const client = useQueryClient()
  const navigate = useNavigate()
  return useMutation({
    mutationFn,
    onSuccess: async () => {
      // Leave the private page first. Otherwise RequireLogin would remember it
      // and open it for the next person who logs in on this computer.
      await navigate('/', { flushSync: true })
      clearDrafts()
      await switchUser(client, null)
    },
  })
}
