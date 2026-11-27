import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { login } from '../api/auth'
import { setCompanyScope } from '../api/client'
import { FullPage } from '../components/FullPage'
import { ME_KEY, useMe } from './useMe'

export function LoginPage() {
  const { data: me } = useMe()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/'

  const mutation = useMutation({
    mutationFn: ({ email, password }: { email: string; password: string }) =>
      login(email, password),
    onSuccess: (user) => {
      setCompanyScope(null) // a fresh sign-in never inherits an opened company
      queryClient.setQueryData(ME_KEY, user)
      navigate(user.must_change_password ? '/change-password' : from, {
        replace: true,
      })
    },
  })

  if (me && !mutation.isPending) return <Navigate to={from} replace />

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    mutation.mutate({
      email: String(form.get('email')),
      password: String(form.get('password')),
    })
  }

  return (
    <FullPage>
      <form onSubmit={submit} className="space-y-4 text-left">
        <h1 className="text-lg font-semibold text-slate-900">Sign in</h1>
        {mutation.error && (
          <p role="alert" className="alert-error">
            {mutation.error.message}
          </p>
        )}
        <div>
          <label className="label" htmlFor="email">
            Email
          </label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="username"
            required
            autoFocus
            className="input"
          />
        </div>
        <div>
          <label className="label" htmlFor="password">
            Password
          </label>
          <input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            className="input"
          />
        </div>
        <button
          type="submit"
          className="btn btn-primary w-full"
          disabled={mutation.isPending}
        >
          {mutation.isPending ? 'Signing in…' : 'Sign in'}
        </button>
        <p className="text-center text-xs text-slate-500">
          New to CARGONEX?{' '}
          <Link to="/signup" className="text-teal-700 hover:underline">
            Start a subscription · AED 350/month
          </Link>
        </p>
      </form>
    </FullPage>
  )
}
