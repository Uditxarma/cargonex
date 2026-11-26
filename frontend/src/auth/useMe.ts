import { useQuery } from '@tanstack/react-query'
import { getMe, type User } from '../api/auth'
import { ApiError } from '../api/client'

export const ME_KEY = ['me']

/** The signed-in user, or null when signed out. The query cache is the auth state. */
export function useMe() {
  return useQuery({
    queryKey: ME_KEY,
    queryFn: (): Promise<User | null> =>
      getMe().catch((e: unknown) => {
        if (e instanceof ApiError && e.status === 401) return null
        throw e
      }),
    staleTime: Infinity,
  })
}
