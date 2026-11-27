import { useQuery } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import { getMe, type Role, type User } from '../api/auth'
import { ApiError, getCompanyScope, subscribeCompanyScope } from '../api/client'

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

/** The company a super admin has open, or null. */
export const useCompanyScope = () =>
  useSyncExternalStore(subscribeCompanyScope, getCompanyScope)

/**
 * What the signed-in user may do right now. A super admin who opened a client company acts
 * as that company's admin (the backend applies the same rule); without one, they only have
 * the platform pages. Call only where a user is signed in (inside RequireRole).
 */
export function useAccess(): {
  user: User
  role: Role
  isSuper: boolean
  companyName: string | null
  /** The admin of an unpaid company: everything but Billing is closed. */
  unpaid: boolean
} {
  const user = useMe().data!
  const scope = useCompanyScope()
  const isSuper = user.role === 'super_admin'
  return {
    user,
    role: isSuper && scope ? 'admin' : user.role,
    isSuper,
    companyName: isSuper ? (scope?.name ?? null) : (user.company?.name ?? null),
    unpaid: !isSuper && user.company?.access === 'unpaid',
  }
}
