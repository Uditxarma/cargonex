import { useMutation, useQueryClient } from '@tanstack/react-query'
import { KeyRound, LogOut, X } from 'lucide-react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import { logout, ROLE_LABEL } from '../api/auth'
import { setCompanyScope } from '../api/client'
import { ME_KEY, useAccess } from '../auth/useMe'
import { navFor } from '../lib/nav'

export function AppShell() {
  // RequireRole renders this only when signed in
  const { user, role, isSuper, companyName, unpaid } = useAccess()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const signOut = useMutation({
    mutationFn: logout,
    onSettled: () => {
      setCompanyScope(null)
      queryClient.clear()
      queryClient.setQueryData(ME_KEY, null)
      navigate('/login', { replace: true })
    },
  })

  function closeCompany() {
    setCompanyScope(null)
    queryClient.removeQueries({
      predicate: (q) => q.queryKey[0] !== ME_KEY[0],
    })
    navigate('/platform/companies')
  }

  return (
    <div className="flex min-h-dvh bg-white text-slate-900">
      <aside className="fixed inset-y-0 left-0 flex w-56 flex-col bg-navy-900 text-slate-300">
        <Link to="/" className="px-5 pt-5 pb-1">
          <span className="text-lg font-bold tracking-[0.25em] text-white">
            CARGO<span className="text-teal-400">NEX</span>
          </span>
        </Link>
        <p className="truncate px-5 pb-4 text-xs text-slate-400">
          {companyName ?? 'Platform'}
        </p>
        <nav className="flex-1 overflow-y-auto px-3 pb-4" aria-label="Main">
          {navFor(role, isSuper, unpaid).map((group, i) => (
            <div key={group.section ?? i} className="mb-4">
              {group.section && (
                <p className="px-2 pb-1 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">
                  {group.section}
                </p>
              )}
              {group.items.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  className={({ isActive }) =>
                    `flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm ${
                      isActive
                        ? 'bg-navy-700 text-white'
                        : 'hover:bg-navy-800 hover:text-white'
                    }`
                  }
                >
                  <Icon size={16} className="shrink-0" />
                  {label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
      </aside>

      <div className="ml-56 flex min-w-0 flex-1 flex-col">
        {isSuper && companyName && (
          <div className="flex items-center justify-between gap-4 bg-amber-50 px-6 py-1.5 text-sm text-amber-900">
            <span>
              Viewing <strong>{companyName}</strong> as its admin. Changes you
              make are real.
            </span>
            <button className="btn py-0.5" onClick={closeCompany}>
              <X size={14} /> Close company
            </button>
          </div>
        )}
        <header className="flex h-14 items-center justify-end gap-4 border-b border-slate-200 px-6">
          <div className="text-right text-sm leading-tight">
            <p className="font-medium">{user.full_name}</p>
            <p className="text-xs text-slate-500">{ROLE_LABEL[user.role]}</p>
          </div>
          <Link to="/change-password" className="btn" title="Change password">
            <KeyRound size={15} />
            <span className="sr-only">Change password</span>
          </Link>
          <button
            className="btn"
            onClick={() => signOut.mutate()}
            disabled={signOut.isPending}
          >
            <LogOut size={15} /> Log out
          </button>
        </header>
        <main className="flex-1 p-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
