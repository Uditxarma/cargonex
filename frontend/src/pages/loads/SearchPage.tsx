import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Download, X } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { type LoadFilters, listLoads, loadsCsvUrl } from '../../api/loads'
import { useAccess } from '../../auth/useMe'
import { EntityPicker } from '../../components/EntityPicker'
import {
  PageHeader,
  Pagination,
  QueryState,
  StatusBadge,
  Table,
} from '../../components/ui'
import { fmtShort } from '../../lib/dates'
import { money } from '../../lib/money'
import {
  ALL_STATUSES,
  STATUS,
  type Status,
  WITH_ACCOUNTS,
} from '../../lib/status'

const PAGE_SIZE = 50

/** Filters live in the URL so a search can be bookmarked or shared. */
function useFilters() {
  const [params, setParams] = useSearchParams()
  const get = (k: string) => params.get(k) ?? undefined
  const filters: LoadFilters = {
    group: 'all',
    q: get('q'),
    status: (get('status')?.split(',').filter(Boolean) ?? []) as Status[],
    date_field: get('date_field') === 'delivery' ? 'delivery' : 'pickup',
    from: get('from'),
    to: get('to'),
    customer_id: get('customer_id'),
    driver_id: get('driver_id'),
    carrier_id: get('carrier_id'),
    invoice_status: get('invoice_status') as LoadFilters['invoice_status'],
    sort: get('sort') ?? '-load_number',
    page: Number(get('page') ?? 1),
    page_size: PAGE_SIZE,
  }
  function set(
    changes: Record<string, string | string[] | number | undefined | null>,
  ) {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(changes)) {
      const value = Array.isArray(v) ? v.join(',') : v
      if (value === undefined || value === null || value === '') next.delete(k)
      else next.set(k, String(value))
    }
    if (!('page' in changes)) next.delete('page') // any filter change goes back to page 1
    setParams(next, { replace: true })
  }
  return {
    filters,
    set,
    clear: () => setParams({}, { replace: true }),
    active: params.size > 0,
  }
}

export function SearchPage() {
  const { filters, set, clear, active } = useFilters()
  const isDispatcher = useAccess().role === 'dispatcher'
  const [text, setText] = useState(filters.q ?? '')
  const query = useQuery({
    queryKey: ['loads', 'search', filters],
    queryFn: () => listLoads(filters),
    placeholderData: keepPreviousData,
  })
  const statuses = filters.status ?? []

  function sortHeader(key: string, label: string) {
    const current = filters.sort?.replace('-', '')
    const desc = filters.sort?.startsWith('-')
    const next = current === key && desc ? key : `-${key}`
    return (
      <th
        aria-sort={
          current === key ? (desc ? 'descending' : 'ascending') : undefined
        }
      >
        <button
          className="inline-flex items-center gap-1 uppercase"
          onClick={() => set({ sort: next })}
        >
          {label}
          {current === key &&
            (desc ? <ArrowDown size={12} /> : <ArrowUp size={12} />)}
        </button>
      </th>
    )
  }

  return (
    <div>
      <PageHeader
        title="Load summary"
        subtitle={
          isDispatcher
            ? 'Your loads, any status, until you send them to Accounts. Click a row to open it.'
            : 'Every load, any status. Click a row to open it.'
        }
        actions={
          <a className="btn" href={loadsCsvUrl(filters)} download>
            <Download size={15} /> Export CSV
          </a>
        }
      />

      <div className="mb-4 space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
        <div className="flex flex-wrap items-end gap-3">
          <form
            className="min-w-56 flex-1"
            onSubmit={(e) => {
              e.preventDefault()
              set({ q: text.trim() })
            }}
          >
            <Labeled label="Search">
              <input
                className="input"
                type="search"
                placeholder="Load #, customer ref or customer"
                value={text}
                onChange={(e) => setText(e.target.value)}
                onBlur={() =>
                  text.trim() !== (filters.q ?? '') && set({ q: text.trim() })
                }
              />
            </Labeled>
          </form>
          <Labeled label="Dates by">
            <select
              className="input w-auto"
              value={filters.date_field}
              onChange={(e) =>
                set({
                  date_field:
                    e.target.value === 'pickup' ? undefined : e.target.value,
                })
              }
            >
              <option value="pickup">Pickup</option>
              <option value="delivery">Delivery</option>
            </select>
          </Labeled>
          <Labeled label="From">
            <input
              type="date"
              className="input w-auto"
              value={filters.from ?? ''}
              onChange={(e) => set({ from: e.target.value })}
            />
          </Labeled>
          <Labeled label="To">
            <input
              type="date"
              className="input w-auto"
              value={filters.to ?? ''}
              onChange={(e) => set({ to: e.target.value })}
            />
          </Labeled>
          {!isDispatcher && (
            <Labeled label="Invoice">
              <select
                className="input w-auto"
                value={filters.invoice_status ?? ''}
                onChange={(e) => set({ invoice_status: e.target.value })}
              >
                <option value="">Any</option>
                <option value="none">Not invoiced</option>
                <option value="open">Invoiced, unpaid</option>
                <option value="paid">Paid</option>
              </select>
            </Labeled>
          )}
        </div>
        <div className="grid gap-3 md:grid-cols-3">
          <Labeled label="Customer">
            <EntityPicker
              list="customers"
              ariaLabel="Customer"
              placeholder="Any customer"
              value={filters.customer_id ?? null}
              onChange={(id) => set({ customer_id: id })}
            />
          </Labeled>
          <Labeled label="Driver">
            <EntityPicker
              list="drivers"
              ariaLabel="Driver"
              placeholder="Any driver"
              value={filters.driver_id ?? null}
              onChange={(id) => set({ driver_id: id })}
            />
          </Labeled>
          <Labeled label="Carrier">
            <EntityPicker
              list="carriers"
              ariaLabel="Carrier"
              placeholder="Any carrier"
              value={filters.carrier_id ?? null}
              onChange={(id) => set({ carrier_id: id })}
            />
          </Labeled>
        </div>
        <div
          className="flex flex-wrap items-center gap-1.5"
          role="group"
          aria-label="Status"
        >
          <span className="mr-1 text-xs font-medium text-slate-500 uppercase">
            Status
          </span>
          {ALL_STATUSES.filter(
            (s) => !isDispatcher || !WITH_ACCOUNTS.includes(s),
          ).map((s) => {
            const on = statuses.includes(s)
            return (
              <button
                key={s}
                aria-pressed={on}
                onClick={() =>
                  set({
                    status: on
                      ? statuses.filter((x) => x !== s)
                      : [...statuses, s],
                  })
                }
                className={`rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${
                  on
                    ? STATUS[s].badge
                    : 'bg-white text-slate-500 ring-slate-200 hover:ring-slate-400'
                }`}
              >
                {STATUS[s].label}
              </button>
            )
          })}
          {active && (
            <button
              className="ml-auto inline-flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900"
              onClick={() => {
                setText('')
                clear()
              }}
            >
              <X size={13} /> Clear filters
            </button>
          )}
        </div>
      </div>

      <QueryState
        query={query}
        isEmpty={(d) => d.items.length === 0}
        empty="No loads match these filters."
      >
        {(data) => (
          <>
            <Table
              dense
              head={
                <tr>
                  {sortHeader('load_number', 'Load #')}
                  {sortHeader('status', 'Status')}
                  {sortHeader('customer', 'Customer')}
                  <th>Ref</th>
                  <th>Lane</th>
                  {sortHeader('pickup_date', 'Pickup')}
                  {sortHeader('delivery_date', 'Delivery')}
                  <th>Driver / carrier</th>
                  <th className="text-right">Total</th>
                  <th className="text-right">Margin</th>
                  <th>Invoice</th>
                </tr>
              }
            >
              {data.items.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50">
                  <td className="font-medium">
                    <Link
                      to={`/loads/${r.id}`}
                      className="text-teal-700 hover:underline"
                    >
                      {r.load_number ?? '—'}
                    </Link>
                  </td>
                  <td>
                    <StatusBadge status={r.status} />
                  </td>
                  <td>{r.customer.name}</td>
                  <td className="text-slate-600">{r.customer_ref ?? ''}</td>
                  <td className="whitespace-nowrap">
                    {place(r.origin)} → {place(r.destination)}
                  </td>
                  <td className="whitespace-nowrap">
                    {fmtShort(r.pickup_date)}
                  </td>
                  <td className="whitespace-nowrap">
                    {fmtShort(r.delivery_date)}
                  </td>
                  <td>
                    {r.driver?.name ?? r.carrier?.name ?? (
                      <span className="text-slate-400">Unassigned</span>
                    )}
                  </td>
                  <td className="text-right tabular-nums">
                    {money(r.customer_total_cents)}
                  </td>
                  <td
                    className={`text-right tabular-nums ${r.margin_cents < 0 ? 'text-red-700' : ''}`}
                  >
                    {money(r.margin_cents)}
                  </td>
                  <td className="whitespace-nowrap">
                    {r.invoice_number
                      ? `#${r.invoice_number} · ${r.invoice_status}`
                      : ''}
                  </td>
                </tr>
              ))}
            </Table>
            <Pagination
              page={filters.page ?? 1}
              pageSize={PAGE_SIZE}
              total={data.total}
              onPage={(page) => set({ page })}
            />
          </>
        )}
      </QueryState>
    </div>
  )
}

const place = (p: { city: string | null; state: string | null } | null) =>
  p ? [p.city, p.state].filter(Boolean).join(', ') || '—' : '—'

function Labeled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-500 uppercase">
        {label}
      </span>
      {children}
    </label>
  )
}
