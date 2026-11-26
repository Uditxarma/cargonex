import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, Plus } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { ROLE_LABEL, type Role, type User } from '../../api/auth'
import {
  createUser,
  listUsers,
  resetPassword,
  updateUser,
  type UserWithPassword,
} from '../../api/users'
import { useMe } from '../../auth/useMe'
import { Drawer } from '../../components/Drawer'
import { toast } from '../../lib/toast'

const ROLES = Object.keys(ROLE_LABEL) as Role[]
const fmt = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString() : 'Never'

export function UsersPage() {
  const me = useMe().data!
  const queryClient = useQueryClient()
  const users = useQuery({ queryKey: ['users'], queryFn: listUsers })
  const [inviting, setInviting] = useState(false)
  const [secret, setSecret] = useState<UserWithPassword | null>(null)

  const onError = (e: Error) => toast(e.message, 'error')
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['users'] })

  const invite = useMutation({
    mutationFn: createUser,
    onSuccess: (u) => {
      refresh()
      setInviting(false)
      setSecret(u)
    },
  })
  const update = useMutation({
    mutationFn: ({ id, ...body }: Pick<User, 'id'> & Partial<User>) =>
      updateUser(id, body),
    onSuccess: (u) => {
      refresh()
      toast(`${u.full_name} updated.`)
    },
    onError,
  })
  const reset = useMutation({
    mutationFn: resetPassword,
    onSuccess: setSecret,
    onError,
  })

  function submitInvite(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    invite.mutate({
      full_name: String(f.get('full_name')),
      email: String(f.get('email')),
      role: f.get('role') as Role,
    })
  }

  return (
    <div>
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold">Users</h1>
          <p className="text-sm text-slate-500">
            Only admins can add people. New users start as Dispatchers.
          </p>
        </div>
        <button
          className="btn btn-primary"
          onClick={() => (invite.reset(), setInviting(true))}
        >
          <Plus size={16} /> Invite user
        </button>
      </div>

      {users.isPending ? (
        <p className="py-10 text-center text-sm text-slate-500">
          Loading users…
        </p>
      ) : users.isError ? (
        <div className="alert-error flex items-center justify-between">
          {users.error.message}
          <button className="btn" onClick={() => users.refetch()}>
            Retry
          </button>
        </div>
      ) : users.data.length === 0 ? (
        <p className="py-10 text-center text-sm text-slate-500">
          No users yet.
        </p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs text-slate-500 uppercase">
              <tr>
                <th className="px-3 py-2 font-medium">Name</th>
                <th className="px-3 py-2 font-medium">Email</th>
                <th className="px-3 py-2 font-medium">Role</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 font-medium">Last login</th>
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.data.map((u) => {
                const self = u.id === me.id
                return (
                  <tr
                    key={u.id}
                    className={u.is_active ? '' : 'text-slate-400'}
                  >
                    <td className="px-3 py-2 font-medium">
                      {u.full_name}
                      {self && (
                        <span className="ml-1.5 text-xs font-normal text-slate-400">
                          (you)
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2">{u.email}</td>
                    <td className="px-3 py-1.5">
                      <select
                        aria-label={`Role for ${u.full_name}`}
                        className="input py-1"
                        value={u.role}
                        disabled={self || update.isPending}
                        onChange={(e) =>
                          update.mutate({
                            id: u.id,
                            role: e.target.value as Role,
                          })
                        }
                      >
                        {ROLES.map((r) => (
                          <option key={r} value={r}>
                            {ROLE_LABEL[r]}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="px-3 py-2">
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                          !u.is_active
                            ? 'bg-slate-100 text-slate-500'
                            : u.must_change_password
                              ? 'bg-amber-50 text-amber-700'
                              : 'bg-teal-50 text-teal-700'
                        }`}
                      >
                        {!u.is_active
                          ? 'Inactive'
                          : u.must_change_password
                            ? 'Invited'
                            : 'Active'}
                      </span>
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {fmt(u.last_login_at)}
                    </td>
                    <td className="px-3 py-1.5 text-right whitespace-nowrap">
                      {!self && (
                        <div className="inline-flex gap-2">
                          <button
                            className="btn"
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
                            className={u.is_active ? 'btn btn-danger' : 'btn'}
                            disabled={update.isPending}
                            onClick={() =>
                              (!u.is_active ||
                                confirm(
                                  `Deactivate ${u.full_name}? They are signed out at once.`,
                                )) &&
                              update.mutate({
                                id: u.id,
                                is_active: !u.is_active,
                              })
                            }
                          >
                            {u.is_active ? 'Deactivate' : 'Reactivate'}
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      <Drawer
        open={inviting}
        title="Invite user"
        onClose={() => setInviting(false)}
      >
        <form onSubmit={submitInvite} className="space-y-4">
          {invite.error && (
            <p role="alert" className="alert-error">
              {invite.error.message}
            </p>
          )}
          <div>
            <label className="label" htmlFor="full_name">
              Full name
            </label>
            <input
              id="full_name"
              name="full_name"
              required
              maxLength={255}
              className="input"
              autoFocus
            />
          </div>
          <div>
            <label className="label" htmlFor="invite-email">
              Email
            </label>
            <input
              id="invite-email"
              name="email"
              type="email"
              required
              maxLength={255}
              className="input"
            />
          </div>
          <div>
            <label className="label" htmlFor="role">
              Role
            </label>
            <select
              id="role"
              name="role"
              defaultValue="dispatcher"
              className="input"
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </select>
          </div>
          <div className="flex gap-2 pt-2">
            <button
              type="submit"
              className="btn btn-primary"
              disabled={invite.isPending}
            >
              {invite.isPending ? 'Creating…' : 'Create user'}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => setInviting(false)}
            >
              Cancel
            </button>
          </div>
        </form>
      </Drawer>

      <Drawer
        open={secret !== null}
        title="Temporary password"
        onClose={() => setSecret(null)}
      >
        {secret && (
          <div className="space-y-4 text-sm">
            <p>
              Give this password to <strong>{secret.full_name}</strong> (
              {secret.email}). They must change it when they first sign in.
            </p>
            <div className="flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50 p-3">
              <code className="flex-1 font-mono text-base break-all">
                {secret.temporary_password}
              </code>
              <button
                className="btn"
                onClick={() =>
                  navigator.clipboard.writeText(secret.temporary_password).then(
                    () => toast('Copied.'),
                    () =>
                      toast('Copy failed; select the text instead.', 'error'),
                  )
                }
              >
                <Copy size={15} /> Copy
              </button>
            </div>
            <p className="text-amber-700">
              This is shown once. It is not stored anywhere you can read it
              again.
            </p>
            <button className="btn btn-primary" onClick={() => setSecret(null)}>
              Done
            </button>
          </div>
        )}
      </Drawer>
    </div>
  )
}
