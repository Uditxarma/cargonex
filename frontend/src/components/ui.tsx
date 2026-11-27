// Small shared building blocks. Plain Tailwind; no component library.
import type { UseQueryResult } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { NavLink } from 'react-router-dom'
import { type Expiry } from '../lib/dates'
import { centsToInput, toCents } from '../lib/money'
import { STATUS, type Status } from '../lib/status'

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">{title}</h1>
        {subtitle && <p className="text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && (
        <div className="flex flex-wrap items-center gap-2">{actions}</div>
      )}
    </div>
  )
}

/** Loading, error (with retry) and empty states for one query, then the content. */
export function QueryState<T>({
  query,
  empty,
  isEmpty,
  children,
}: {
  query: UseQueryResult<T>
  empty?: ReactNode
  isEmpty?: (data: T) => boolean
  children: (data: T) => ReactNode
}) {
  if (query.isPending)
    return <p className="py-10 text-center text-sm text-slate-500">Loading…</p>
  if (query.isError)
    return (
      <div className="alert-error flex items-center justify-between gap-3">
        <span>{query.error.message}</span>
        <button className="btn" onClick={() => query.refetch()}>
          Retry
        </button>
      </div>
    )
  if (isEmpty?.(query.data))
    return (
      <div className="rounded-lg border border-dashed border-slate-300 p-10 text-center text-sm text-slate-500">
        {empty ?? 'Nothing here yet.'}
      </div>
    )
  return <>{children(query.data)}</>
}

export function StatusBadge({ status }: { status: Status }) {
  const s = STATUS[status]
  return (
    <span
      className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset ${s.badge}`}
    >
      {s.label}
    </span>
  )
}

export function ExpiryDot({ state, title }: { state: Expiry; title?: string }) {
  if (state !== 'expired' && state !== 'soon') return null
  return (
    <span
      title={
        title ??
        (state === 'expired' ? 'Expired document' : 'Expires within 30 days')
      }
      className={`inline-block size-2 shrink-0 rounded-full ${state === 'expired' ? 'bg-red-500' : 'bg-amber-400'}`}
    >
      <span className="sr-only">
        {state === 'expired' ? 'Expired' : 'Expiring soon'}
      </span>
    </span>
  )
}

export function Pagination({
  page,
  pageSize,
  total,
  onPage,
}: {
  page: number
  pageSize: number
  total: number
  onPage: (page: number) => void
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  if (total <= pageSize) return null
  return (
    <div className="mt-3 flex items-center justify-end gap-2 text-sm text-slate-600">
      <span>
        {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} of{' '}
        {total}
      </span>
      <button
        className="btn px-2"
        disabled={page <= 1}
        onClick={() => onPage(page - 1)}
        aria-label="Previous page"
      >
        <ChevronLeft size={16} />
      </button>
      <button
        className="btn px-2"
        disabled={page >= pages}
        onClick={() => onPage(page + 1)}
        aria-label="Next page"
      >
        <ChevronRight size={16} />
      </button>
    </div>
  )
}

/** Label + control + optional field error, stacked. */
export function Field({
  label,
  error,
  children,
  className = '',
  hint,
}: {
  label: string
  error?: string
  children: ReactNode
  className?: string
  hint?: string
}) {
  return (
    <label className={`block ${className}`}>
      <span className="label">{label}</span>
      {children}
      {hint && !error && (
        <span className="mt-0.5 block text-xs text-slate-500">{hint}</span>
      )}
      {error && (
        <span className="mt-0.5 block text-xs text-red-700">{error}</span>
      )}
    </label>
  )
}

/**
 * Money input (AED) that reports fils. Keeps its own text while typing, so "12." does not
 * jump to "12.00"; it re-syncs when the value changes from outside.
 */
export function MoneyInput({
  value,
  onChange,
  id,
  placeholder = '0.00',
  disabled,
  ariaLabel,
  prefix = 'AED',
}: {
  value: number | null
  onChange: (cents: number | null) => void
  id?: string
  placeholder?: string
  disabled?: boolean
  ariaLabel?: string
  prefix?: string
}) {
  const [text, setText] = useState(centsToInput(value))
  const [seen, setSeen] = useState(value)
  if (value !== seen) {
    // outside change (reset, load from server): show it, unless it is what we typed
    setSeen(value)
    if (toCents(text) !== value) setText(centsToInput(value))
  }
  return (
    <div className="relative">
      {prefix && (
        <span className="pointer-events-none absolute inset-y-0 left-2.5 flex items-center text-sm text-slate-400">
          {prefix}
        </span>
      )}
      <input
        id={id}
        aria-label={ariaLabel}
        inputMode="decimal"
        className={`input text-right tabular-nums ${prefix ? (prefix.length > 1 ? 'pl-11' : 'pl-6') : ''}`}
        placeholder={placeholder}
        value={text}
        disabled={disabled}
        onChange={(e) => {
          setText(e.target.value)
          onChange(toCents(e.target.value))
        }}
      />
    </div>
  )
}

export function Tabs({
  tabs,
}: {
  tabs: { to: string; label: string; end?: boolean }[]
}) {
  return (
    <nav
      className="mb-4 flex gap-1 border-b border-slate-200"
      aria-label="Sections"
    >
      {tabs.map((t) => (
        <NavLink
          key={t.to}
          to={t.to}
          end={t.end}
          className={({ isActive }) =>
            `-mb-px border-b-2 px-3 py-2 text-sm font-medium ${
              isActive
                ? 'border-teal-600 text-teal-700'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`
          }
        >
          {t.label}
        </NavLink>
      ))}
    </nav>
  )
}

/** Button-style tabs held in local state (load detail, receivables). */
export function TabButtons<T extends string>({
  value,
  onChange,
  options,
}: {
  value: T
  onChange: (v: T) => void
  options: { value: T; label: ReactNode }[]
}) {
  return (
    <div className="mb-4 flex gap-1 border-b border-slate-200" role="tablist">
      {options.map((o) => (
        <button
          key={o.value}
          role="tab"
          aria-selected={value === o.value}
          onClick={() => onChange(o.value)}
          className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${
            value === o.value
              ? 'border-teal-600 text-teal-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

/** Table shell with the house style; pass <tr>s as children. */
export function Table({
  head,
  children,
  dense,
}: {
  head: ReactNode
  children: ReactNode
  dense?: boolean
}) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table
        className={`w-full text-left ${dense ? 'text-[13px]' : 'text-sm'}`}
      >
        <thead className="bg-slate-50 text-xs text-slate-500 uppercase [&_th]:px-3 [&_th]:py-2 [&_th]:font-medium [&_th]:whitespace-nowrap">
          {head}
        </thead>
        <tbody className="divide-y divide-slate-100 [&_td]:px-3 [&_td]:py-2">
          {children}
        </tbody>
      </table>
    </div>
  )
}
