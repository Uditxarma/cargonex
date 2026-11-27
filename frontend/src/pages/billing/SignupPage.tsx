import { useMutation, useQuery } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { signup, signupStatus } from '../../api/billing'
import { FullPage } from '../../components/FullPage'

/** Public: a trucking company subscribes (AED 350/month) and pays on Stripe. */
export function SignupPage() {
  const [params] = useSearchParams()
  const [mismatch, setMismatch] = useState(false)
  const start = useMutation({
    mutationFn: signup,
    onSuccess: ({ url }) => window.location.assign(url),
  })

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    const password = String(f.get('password'))
    setMismatch(password !== String(f.get('repeat')))
    if (password !== String(f.get('repeat'))) return
    start.mutate({
      company_name: String(f.get('company_name')),
      admin_name: String(f.get('admin_name')),
      email: String(f.get('email')),
      phone: String(f.get('phone') || '') || undefined,
      password,
    })
  }

  return (
    <FullPage>
      <form onSubmit={submit} className="space-y-3 text-left">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">
            Start your subscription
          </h1>
          <p className="text-slate-500">
            <strong className="text-slate-900">AED 350 per month</strong> for
            your company. Cancel any time.
          </p>
        </div>
        {params.get('canceled') !== null && !start.error && (
          <p className="rounded-md bg-amber-50 px-3 py-2 text-amber-800">
            Payment was not completed. Sign in with the email you chose to
            finish paying.
          </p>
        )}
        {start.error && (
          <p role="alert" className="alert-error">
            {start.error.message}
          </p>
        )}
        <Input name="company_name" label="Company name" autoFocus />
        <Input name="admin_name" label="Your full name" />
        <Input name="email" label="Work email (your sign-in)" type="email" />
        <Input
          name="phone"
          label="Phone (optional)"
          type="tel"
          required={false}
        />
        <Input
          name="password"
          label="Password (12+ characters)"
          type="password"
          autoComplete="new-password"
        />
        <Input
          name="repeat"
          label="Repeat password"
          type="password"
          autoComplete="new-password"
        />
        {mismatch && <p className="alert-error">The passwords differ.</p>}
        <button
          type="submit"
          className="btn btn-primary w-full"
          disabled={start.isPending}
        >
          {start.isPending ? 'Opening payment…' : 'Continue to payment'}
        </button>
        <p className="text-center text-xs text-slate-500">
          Secure card payment by Stripe. Already a customer?{' '}
          <Link to="/login" className="text-teal-700 hover:underline">
            Sign in
          </Link>
        </p>
      </form>
    </FullPage>
  )
}

/** Stripe sends the new client back here after paying. */
export function SignupSuccessPage() {
  const [params] = useSearchParams()
  const sessionId = params.get('session_id') ?? ''
  const status = useQuery({
    queryKey: ['signup-status', sessionId],
    queryFn: () => signupStatus(sessionId),
    enabled: !!sessionId,
    // The payment may take a few seconds to be confirmed.
    refetchInterval: (q) => (q.state.data?.paid ? false : 3000),
  })
  const paid = status.data?.paid
  return (
    <FullPage>
      {paid ? (
        <div className="space-y-3">
          <h1 className="text-lg font-semibold text-slate-900">
            Welcome, {status.data?.company_name}
          </h1>
          <p>Your subscription is active. Sign in to add your team.</p>
          <Link to="/login" className="btn btn-primary w-full">
            Sign in
          </Link>
        </div>
      ) : status.isError ? (
        <p className="alert-error">{status.error.message}</p>
      ) : (
        <p>Confirming your payment…</p>
      )}
    </FullPage>
  )
}

function Input({
  name,
  label,
  type = 'text',
  required = true,
  autoFocus,
  autoComplete,
}: {
  name: string
  label: string
  type?: string
  required?: boolean
  autoFocus?: boolean
  autoComplete?: string
}) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <input
        name={name}
        type={type}
        required={required}
        autoFocus={autoFocus}
        autoComplete={autoComplete}
        maxLength={255}
        className="input"
      />
    </label>
  )
}
