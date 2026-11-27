import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useState } from 'react'
import { ROLE_LABEL } from '../../api/auth'
import {
  listAllUsers,
  listCompanies,
  resetAnyPassword,
  setUserActive,
} from '../../api/platform'
import type { UserWithPassword } from '../../api/users'
import { useMe } from '../../auth/useMe'
import { TempPasswordDrawer } from '../../components/TempPasswordDrawer'
import { PageHeader, QueryState, Table } from '../../components/ui'
import { fmtDateTime } from '../../lib/dates'
import { toast } from '../../lib/toast'

/** Super admin: every user of every company. */
export function PlatformUsersPage() {
  const me = useMe().data!
  const queryClient = useQueryClient()
  const [companyId, setCompanyId] = useState('')
  const [q, setQ] = useState('')
  const [secret, setSecret] = useState<UserWithPassword | null>(null)
  const companies = useQuery({
    queryKey: ['platform', 'companies'],
    queryFn: listCompanies,
  })
  const users = useQuery({
    queryKey: ['platform', 'users', companyId, q],
    queryFn: () => listAllUsers({ company_id: companyId, q }),
  })
  const onError = (e: Error) => toast(e.message, 'error')
  const toggle = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) =>
      setUserActive(id, active),
    onSuccess: (u) => {
      queryClient.invalidateQueries({ queryKey: ['platform'] })
      toast(`${u.full_name} ${u.is_active ? 'reactivated' : 'deactivated'}.`)
    },
    onError,
  })
  const reset = useMutation({
    mutationFn: resetAnyPassword,
    onSuccess: setSecret,
    onError,
  })

  return (
    <div>
      <PageHeader
        title="All users"
        subtitle="Everyone who can sign in, across every company."
        actions={
          <div className="flex gap-2">
            <select
              className="input w-56"
              aria-label="Company"
              value={companyId}
              onChange={(e) => setCompanyId(e.target.value)}
            >
              <option value="">All companies</option>
              {companies.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <label className="relative">
              <Search
                size={15}
                className="pointer-events-none absolute top-2.5 left-2.5 text-slate-400"
              />
              <input
                className="input w-56 pl-8"
                placeholder="Name, email or company"
                aria-label="Search users"
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
            </label>
          </div>
        }
      />
      <QueryState
        query={users}
        isEmpty={(d) => d.length === 0}
        empty="No users match."
      >
        {(list) => (
          <Table
            head={
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Company</th>
                <th>Role</th>
                <th>Status</th>
                <th>Last login</th>
                <th />
              </tr>
            }
          >
            {list.map((u) => (
              <tr key={u.id} className={u.is_active ? '' : 'text-slate-400'}>
                <td className="font-medium">{u.full_name}</td>
                <td>{u.email}</td>
                <td>{u.company_name ?? 'CARGONEX'}</td>
                <td>{ROLE_LABEL[u.role]}</td>
                <td>
                  {!u.is_active
                    ? 'Inactive'
                    : u.must_change_password
                      ? 'Invited'
                      : 'Active'}
                </td>
                <td className="whitespace-nowrap">
                  {u.last_login_at ? fmtDateTime(u.last_login_at) : 'Never'}
                </td>
                <td className="text-right whitespace-nowrap">
                  {u.id !== me.id && (
                    <div className="inline-flex gap-1.5">
                      <button
                        className="btn py-1"
                        disabled={reset.isPending}
                        onClick={() =>
                          confirm(
                            `Reset the password for ${u.full_name}? They will be signed out.`,
                          ) && reset.mutate(u.id)
                        }
                      >
                        Reset password
                      </button>
                      <button
                        className={
                          u.is_active ? 'btn btn-danger py-1' : 'btn py-1'
                        }
                        disabled={toggle.isPending}
                        onClick={() =>
                          (!u.is_active ||
                            confirm(
                              `Deactivate ${u.full_name}? They are signed out at once.`,
                            )) &&
                          toggle.mutate({ id: u.id, active: !u.is_active })
                        }
                      >
                        {u.is_active ? 'Deactivate' : 'Reactivate'}
                      </button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </QueryState>
      <TempPasswordDrawer secret={secret} onClose={() => setSecret(null)} />
    </div>
  )
}
