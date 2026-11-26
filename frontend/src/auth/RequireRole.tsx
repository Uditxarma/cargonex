import { Navigate, Outlet, useLocation } from 'react-router-dom'
import type { Role } from '../api/auth'
import { FullPage } from '../components/FullPage'
import { useMe } from './useMe'

/** Route guard. No roles = any signed-in user. The backend enforces the same rules. */
export function RequireRole({ roles }: { roles?: Role[] }) {
  const { data: user, isPending, isError, refetch } = useMe()
  const location = useLocation()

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
  if (roles && !roles.includes(user.role))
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
