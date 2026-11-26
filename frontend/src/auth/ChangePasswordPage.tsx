import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { changePassword } from '../api/auth'
import { FullPage } from '../components/FullPage'
import { toast } from '../lib/toast'
import { ME_KEY, useMe } from './useMe'

export function ChangePasswordPage() {
  const { data: me, isPending } = useMe()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [mismatch, setMismatch] = useState(false)

  const mutation = useMutation({
    mutationFn: (v: { current: string; next: string }) =>
      changePassword(v.current, v.next),
    onSuccess: (user) => {
      queryClient.setQueryData(ME_KEY, user)
      toast('Password changed.')
      navigate('/', { replace: true })
    },
  })

  if (isPending) return <FullPage>Loading…</FullPage>
  if (!me) return <Navigate to="/login" replace />

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    const next = String(form.get('next'))
    setMismatch(next !== form.get('confirm'))
    if (next === form.get('confirm'))
      mutation.mutate({ current: String(form.get('current')), next })
  }

  const error = mismatch
    ? 'The new passwords do not match.'
    : mutation.error?.message
  return (
    <FullPage>
      <form onSubmit={submit} className="space-y-4 text-left">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">
            Set a new password
          </h1>
          {me.must_change_password && (
            <p className="mt-1 text-sm text-slate-600">
              You need to choose your own password before you continue.
            </p>
          )}
        </div>
        {error && (
          <p role="alert" className="alert-error">
            {error}
          </p>
        )}
        <input
          type="text"
          name="username"
          autoComplete="username"
          value={me.email}
          readOnly
          hidden
        />
        <div>
          <label className="label" htmlFor="current">
            {me.must_change_password
              ? 'Temporary password'
              : 'Current password'}
          </label>
          <input
            id="current"
            name="current"
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            className="input"
          />
        </div>
        <div>
          <label className="label" htmlFor="next">
            New password
          </label>
          <input
            id="next"
            name="next"
            type="password"
            autoComplete="new-password"
            required
            minLength={12}
            className="input"
          />
          <p className="mt-1 text-xs text-slate-500">
            At least 12 characters. Avoid common passwords.
          </p>
        </div>
        <div>
          <label className="label" htmlFor="confirm">
            Repeat new password
          </label>
          <input
            id="confirm"
            name="confirm"
            type="password"
            autoComplete="new-password"
            required
            minLength={12}
            className="input"
          />
        </div>
        <button
          type="submit"
          className="btn btn-primary w-full"
          disabled={mutation.isPending}
        >
          {mutation.isPending ? 'Saving…' : 'Save password'}
        </button>
        {!me.must_change_password && (
          <Link
            to="/"
            className="block text-center text-sm text-slate-500 hover:text-slate-700"
          >
            Cancel
          </Link>
        )}
      </form>
    </FullPage>
  )
}
