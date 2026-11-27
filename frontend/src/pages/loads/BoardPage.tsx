import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { Clock, Plus, Search } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { listLoads, type LoadRow, moveLoad } from '../../api/loads'
import { useAccess } from '../../auth/useMe'
import { PageHeader, QueryState, StatusBadge, Table } from '../../components/ui'
import { fmtDateTime, fmtShort, hoursSince } from '../../lib/dates'
import { BOARD_STATUSES, STATUS, type Status } from '../../lib/status'
import { toast } from '../../lib/toast'

const place = (p: LoadRow['origin']) =>
  p ? [p.city, p.state].filter(Boolean).join(', ') || '—' : '—'

export function BoardPage() {
  const canEdit = useAccess().role !== 'accounts'
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [statuses, setStatuses] = useState<Status[]>([])

  const filters = {
    group: 'board' as const,
    q,
    from,
    to,
    status: statuses,
    sort: 'pickup_date',
    page_size: 500,
  }
  const board = useQuery({
    queryKey: ['loads', 'board', filters],
    queryFn: () => listLoads(filters),
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
    placeholderData: keepPreviousData,
  })

  const toggle = (s: Status) =>
    setStatuses((cur) =>
      cur.includes(s) ? cur.filter((x) => x !== s) : [...cur, s],
    )

  return (
    <div>
      <PageHeader
        title="Dispatch board"
        subtitle="Pending through In Yard. Delivered loads are in Load Summary until you send them to Accounts (To Invoice). Refreshes every 30 seconds."
        actions={
          canEdit && (
            <>
              <Link to="/loads/new?pending=1" className="btn">
                <Plus size={15} /> New pending load
              </Link>
              <Link to="/loads/new" className="btn btn-primary">
                <Plus size={16} /> New load
              </Link>
            </>
          )
        }
      />

      <div className="mb-3 flex flex-wrap items-end gap-2">
        <div className="relative w-64">
          <Search
            size={15}
            className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-slate-400"
          />
          <input
            className="input pl-8"
            placeholder="Load #, customer, reference…"
            aria-label="Search loads"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        <label className="text-xs text-slate-500">
          Pickup from
          <input
            type="date"
            className="input"
            value={from}
            onChange={(e) => setFrom(e.target.value)}
          />
        </label>
        <label className="text-xs text-slate-500">
          to
          <input
            type="date"
            className="input"
            value={to}
            onChange={(e) => setTo(e.target.value)}
          />
        </label>
        <div className="flex flex-wrap gap-1.5" aria-label="Status filter">
          {BOARD_STATUSES.map((s) => (
            <button
              key={s}
              type="button"
              aria-pressed={statuses.includes(s)}
              onClick={() => toggle(s)}
              className={`rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${
                statuses.includes(s)
                  ? STATUS[s].badge
                  : 'bg-white text-slate-500 ring-slate-200 hover:bg-slate-50'
              }`}
            >
              {STATUS[s].label}
            </button>
          ))}
          {statuses.length > 0 && (
            <button
              className="px-1 text-xs text-teal-700 hover:underline"
              onClick={() => setStatuses([])}
            >
              Clear
            </button>
          )}
        </div>
      </div>

      <QueryState
        query={board}
        isEmpty={(d) => d.items.length === 0}
        empty={
          q || from || to || statuses.length
            ? 'No loads match these filters.'
            : 'No loads on the board. Create one with “New load”.'
        }
      >
        {(data) => (
          <Table
            dense
            head={
              <tr>
                <th>Load</th>
                <th>Status</th>
                <th>Customer</th>
                <th>Ref</th>
                <th>Origin → Destination</th>
                <th>Pickup</th>
                <th>Delivery</th>
                <th>Driver / Carrier</th>
                <th>Truck</th>
                <th>Last check call</th>
              </tr>
            }
          >
            {data.items.map((row) => (
              <BoardRow
                key={row.id}
                row={row}
                canEdit={canEdit}
                onOpen={() => navigate(`/loads/${row.id}`)}
              />
            ))}
          </Table>
        )}
      </QueryState>

      <div
        className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500"
        aria-label="Status legend"
      >
        Legend:
        {BOARD_STATUSES.map((s) => (
          <StatusBadge key={s} status={s} />
        ))}
        <span className="ml-2 inline-flex items-center gap-1 text-amber-700">
          <Clock size={12} /> no check call in 4+ hours while on route
        </span>
      </div>
    </div>
  )
}

function BoardRow({
  row,
  canEdit,
  onOpen,
}: {
  row: LoadRow
  canEdit: boolean
  onOpen: () => void
}) {
  const queryClient = useQueryClient()
  const move = useMutation({
    mutationFn: (to: Status) => moveLoad(row.id, to, row.version),
    onSuccess: (load) => {
      queryClient.invalidateQueries({ queryKey: ['loads'] })
      queryClient.setQueryData(['load', load.id], load)
      toast(
        `Load ${load.load_number ? `#${load.load_number}` : ''} is now ${STATUS[load.status].label}.`,
      )
    },
    onError: (e) => {
      toast(e.message, 'error')
      queryClient.invalidateQueries({ queryKey: ['loads'] })
    },
  })
  const last = row.recent_check_calls[0]
  const stale =
    row.status === 'on_route' && (!last || hoursSince(last.created_at) >= 4)
  const who = row.driver ?? row.carrier

  return (
    <tr className="group cursor-pointer hover:bg-slate-50" onClick={onOpen}>
      <td className="font-semibold whitespace-nowrap text-slate-900">
        {row.load_number ? `#${row.load_number}` : '—'}
      </td>
      <td onClick={(e) => e.stopPropagation()}>
        {canEdit && row.allowed_moves.length > 0 ? (
          <select
            aria-label={`Status of load ${row.load_number ?? 'pending'}`}
            className={`cursor-pointer rounded-full border-0 py-0.5 pr-6 pl-2 text-xs font-medium ring-1 ring-inset ${STATUS[row.status].badge}`}
            value={row.status}
            disabled={move.isPending}
            onChange={(e) => {
              const to = e.target.value as Status
              if (
                to === 'deleted' &&
                !confirm('Delete this load? You can restore it later.')
              )
                return
              move.mutate(to)
            }}
          >
            <option value={row.status}>{STATUS[row.status].label}</option>
            {row.allowed_moves.map((s) => (
              <option key={s} value={s}>
                → {STATUS[s].label}
              </option>
            ))}
          </select>
        ) : (
          <StatusBadge status={row.status} />
        )}
      </td>
      <td className="max-w-44 truncate">{row.customer.name}</td>
      <td className="text-slate-500">{row.customer_ref ?? '—'}</td>
      <td className="whitespace-nowrap">
        {place(row.origin)} <span className="text-slate-400">→</span>{' '}
        {place(row.destination)}
      </td>
      <td className="whitespace-nowrap">{fmtShort(row.pickup_date)}</td>
      <td className="whitespace-nowrap">{fmtShort(row.delivery_date)}</td>
      <td className="whitespace-nowrap">
        {who ? (
          <>
            {who.name}
            {who.phone && (
              <span className="block text-xs text-slate-500">{who.phone}</span>
            )}
          </>
        ) : (
          <span className="text-slate-400">Unassigned</span>
        )}
      </td>
      <td>{row.truck_unit ?? '—'}</td>
      <td className="relative whitespace-nowrap">
        <span
          className={
            stale
              ? 'inline-flex items-center gap-1 font-medium text-amber-700'
              : ''
          }
        >
          {stale && <Clock size={12} />}
          {last
            ? `${[last.city, last.state].filter(Boolean).join(', ') || 'Note'} · ${fmtDateTime(last.created_at)}`
            : '—'}
        </span>
        {row.recent_check_calls.length > 0 && (
          // hover card with the last 3 check calls
          <div className="pointer-events-none absolute top-full right-0 z-20 mt-1 hidden w-80 rounded-md border border-slate-200 bg-white p-3 text-left text-xs whitespace-normal shadow-lg group-hover:block">
            <p className="mb-1 font-semibold text-slate-700">
              Recent check calls
            </p>
            <ul className="space-y-1.5">
              {row.recent_check_calls.map((c) => (
                <li key={c.id}>
                  <span className="font-medium">
                    {[c.city, c.state].filter(Boolean).join(', ') || '—'}
                  </span>{' '}
                  <span className="text-slate-500">
                    {fmtDateTime(c.created_at)}
                  </span>
                  {c.is_late && (
                    <span className="ml-1 font-semibold text-red-700">
                      LATE
                    </span>
                  )}
                  {c.note && (
                    <span className="block text-slate-600">{c.note}</span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
      </td>
    </tr>
  )
}
