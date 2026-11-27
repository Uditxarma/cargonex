import { Navigate, Outlet, useLocation } from 'react-router-dom'
import type { Role } from '../api/auth'
import { FullPage } from '../components/FullPage'
import { useCompanyScope, useMe } from './useMe'

/**
 * Route guard. No roles = any signed-in user. The backend enforces the same rules.
 * A super admin counts as 'admin' inside the company they opened; company pages send them
 * to the company list until they open one. `platform` pages check the real role instead.
 */
export function RequireRole({
  roles,
  platform = false,
}: {
  roles?: Role[]
  platform?: boolean
}) {
  const { data: user, isPending, isError, refetch } = useMe()
  const location = useLocation()
  const scope = useCompanyScope()

  if (isPending) return <FullPage>Loading…</FullPage>
  if (isError)
    return (
      <FullPage>
        <p>Cannot reach the server.</p>
        <button className="btn mt-3" onClick={() => refetch()}>
          Try again
        </button>
      </FullPage>
    )
  if (!user)
    return <Navigate to="/login" state={{ from: location.pathname }} replace />
  if (user.must_change_password)
    return <Navigate to="/change-password" replace />
  if (
    user.company?.access === 'unpaid' &&
    location.pathname !== '/billing' &&
    roles
  )
    return <Navigate to="/billing" replace />
  if (!roles) return <Outlet />

  const isSuper = user.role === 'super_admin'
  const role: Role = isSuper && !platform && scope ? 'admin' : user.role
  if (isSuper && !platform && role === 'super_admin')
    return <Navigate to="/platform/companies" replace />
  if (!roles.includes(role))
    return (
      <div className="p-8">
        <h1 className="text-lg font-semibold text-slate-900">No access</h1>
        <p className="mt-1 text-sm text-slate-600">
          Your role cannot open this page.
        </p>
      </div>
    )
  return <Outlet />
}
